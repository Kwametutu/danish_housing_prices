"""The refresh, offline, on a frozen set of real downloaded files, with faults planted.

The files are a copy kept under ``fixtures``, so a new release cannot break a test.

Check IDs (DP-...) are those of the pipeline checklist the project follows.
"""

import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import urllib.error
from pathlib import Path

import pandas as pd
import pytest

import checks
import context
import extract
import pipeline
import weather

REPO = Path(__file__).resolve().parent.parent
REAL = {p.name: p.read_text(encoding="utf-8")
        for p in (REPO / "tests/fixtures/bronze").iterdir() if p.suffix in (".csv", ".px", ".json")}


def test_no_data_file_is_ignored_by_git():
    """A global ignore of *.csv once left the test data out of the repository."""
    # Every data folder but silver, which is rebuilt: a new folder is covered by itself.
    files = [str(p.relative_to(REPO))
             for folder in ("data", "tests/fixtures", "assets")  # and the footer's logo
             for p in (REPO / folder).rglob("*")
             if p.is_file() and p.suffix != ".part" and p.name != ".DS_Store"
             and "silver" not in p.parts]
    ignored = subprocess.run(["git", "-C", str(REPO), "check-ignore", "--stdin"],
                             input="\n".join(files), capture_output=True, text=True).stdout
    assert ignored == ""


@pytest.mark.parametrize("works_on_try, outcome, tries", [(1, "reached", 1), (3, "reached", 3),
                                                          (5, "reached", 5), (9, "gave up", 5)])
def test_the_scheduled_job_tries_github_again(tmp_path, works_on_try, outcome, tries):
    """Runs failed because the network was not up yet (a wake) or dropped for several minutes
    (11 December 2026, 'Could not resolve host'): the job waits about 22 minutes before it fails."""
    script = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")
    function = re.search(r"^reach_github\(\) \{.*?^\}", script, re.S | re.M)[0]
    stubbed = f"""
LOG=/dev/null
sleep() {{ :; }}
limit() {{ echo x >> '{tmp_path}/tries'; [ $(wc -l < '{tmp_path}/tries') -ge {works_on_try} ]; }}
{function}
reach_github && echo reached || echo 'gave up'
"""
    ran = subprocess.run(["bash", "-c", stubbed], capture_output=True, text=True)
    assert ran.stdout.strip() == outcome
    assert len((tmp_path / "tries").read_text().split()) == tries


class Fake:
    """Stands in for the publishers."""

    def __init__(self, files=None, stamp="2026-11-30T08:00:00"):
        self.files = dict(REAL if files is None else files)
        self.stamp = stamp
        self.downloads = 0
        self.asked = []

    def releases(self):
        first = self.stamp == "2026-11-30T08:00:00"
        tables = ("EJ56", "EJEN77", "POSTNR2", "SOGN1", "BY1", "KMGALDER", "KMSTA005", "KMST007A", "KMSTA009", "DMI",
                  "ENERGINET", *context.TABLES)
        return {"table_updated": {t: self.stamp for t in tables},
                "finans_danmark_released": "2026-09-18" if first else self.stamp[:10],
                "finans_danmark_tables": {t: "2026-09-18" if first else self.stamp[:10]
                                          for t in ("BM010", "BM020", "BM030", "BM011", "BM021")}}

    def download(self, names):
        self.downloads += 1
        self.asked.append(sorted(names))
        return {name: self.files[name] for name in names}


def checksums(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    root = tmp_path_factory.mktemp("first")
    pipeline.run(root, Fake())
    return root


@pytest.fixture
def held(first, tmp_path):
    """A data folder with one good publication in it."""
    shutil.copytree(first, tmp_path / "data")
    return tmp_path / "data"


def refused(held, files, match):
    before = checksums(held)
    with pytest.raises(checks.Refused, match=match):
        pipeline.run(held, Fake(files, stamp="2027-03-01T08:00:00"))
    assert checksums(held) == before, "a refused delivery must change nothing"


def edit(name, change):
    files = dict(REAL)
    files[name] = change(files[name])
    return files


def test_nothing_new_means_nothing_downloaded_and_nothing_changed(held):
    source, before = Fake(), checksums(held)
    assert pipeline.run(held, source).startswith("no change")
    assert source.downloads == 0
    assert checksums(held) == before


def test_the_same_delivery_gives_the_same_bytes(held):
    before = checksums(held)
    assert pipeline.run(held, Fake(), force=True).startswith("published")
    assert checksums(held) == before


def test_the_transform_runs_again_with_no_network(held):
    before = checksums(held)
    pipeline.run(held, None, offline=True)
    assert checksums(held) == before


def test_an_error_page_is_not_data(held):
    refused(held, {**REAL, "ej56.csv": "<html>Service unavailable</html>"}, "ej56.csv")


def test_an_empty_answer_is_not_data(held):
    refused(held, {**REAL, "ejen77.csv": ""}, "ejen77.csv")


def test_a_renamed_column_stops_the_run(held):
    refused(held, edit("ej56.csv", lambda t: t.replace("INDHOLD", "VALUE", 1)), "INDHOLD")


def test_a_value_that_cannot_be_read_is_reported_not_blanked(held):
    refused(held, edit("ej56.csv", lambda t: t.replace(";40.5", ";40,5", 1)), "40,5")


def test_a_repeated_row_stops_the_run(held):
    def twice(text):
        lines = text.splitlines(keepends=True)
        return "".join([*lines, lines[1] if lines[1].endswith("\n") else lines[1] + "\n"])

    refused(held, edit("ej56.csv", twice), "twice")


def test_half_a_delivery_is_not_published(held):
    def half(text):
        lines = text.splitlines(keepends=True)
        return "".join(lines[: len(lines) // 2])

    refused(held, edit("ej56.csv", half), "fewer|vanished|missing")


def test_an_older_delivery_never_replaces_a_newer_one(held):
    def without_newest(text):
        lines = text.splitlines(keepends=True)
        newest = max(line.split(";")[-2] for line in lines[1:])
        return "".join([lines[0], *[ln for ln in lines[1:] if ln.split(";")[-2] != newest]])

    files = edit("ej56.csv", without_newest)
    files["ejen77.csv"] = without_newest(files["ejen77.csv"])
    refused(held, files, "fewer|older|vanished")


def test_a_failure_while_publishing_leaves_everything_as_it_was(held, monkeypatch):
    before, real_replace, calls = checksums(held), os.replace, []

    def fails_on_the_fifth(source, target):
        calls.append(target)
        if len(calls) == 5:
            raise OSError("disk full")
        real_replace(source, target)

    monkeypatch.setattr(pipeline.os, "replace", fails_on_the_fifth)
    changed = edit("ej56.csv", lambda t: t.replace(";40.5", ";40.6", 1))
    with pytest.raises(OSError):
        pipeline.run(held, Fake(changed, stamp="2027-03-01T08:00:00"))
    assert checksums(held) == before


def test_a_revised_past_value_is_published_and_listed(held):
    changed = edit("ej56.csv", lambda t: t.replace("000;0111;100;1999K1;40.5",
                                                   "000;0111;100;1999K1;40.6", 1))
    pipeline.run(held, Fake(changed, stamp="2027-03-01T08:00:00"))
    revisions = pd.read_csv(held / "gold/revisions.csv", dtype={"area_code": str})
    assert revisions[["measure", "old", "new"]].values.tolist() == [["price_index", 40.5, 40.6]]


def test_rewriting_history_needs_a_person(held):
    def rebased(text):
        frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
        index = (frame.TAL == "100") & (frame.INDHOLD != "..")
        frame.loc[index, "INDHOLD"] = (frame.loc[index, "INDHOLD"].astype(float) * 0.9).round(1).astype(str)
        return frame.to_csv(sep=";", index=False, lineterminator="\n")

    files = edit("ej56.csv", rebased)
    refused(held, files, "accept-revisions")
    pipeline.run(held, Fake(files, stamp="2027-03-01T08:00:00"), accept_revisions=True)


def test_transient_failures_are_retried_and_others_are_not():
    def flaky(error, times):
        seen = []

        def call():
            seen.append(1)
            if len(seen) <= times:
                raise error
            return "ok"

        return call, seen

    call, seen = flaky(urllib.error.URLError("timed out"), 2)
    assert extract.with_retries(call, sleep=lambda s: None) == "ok" and len(seen) == 3
    call, seen = flaky(urllib.error.HTTPError("u", 503, "busy", {}, None), 1)
    assert extract.with_retries(call, sleep=lambda s: None) == "ok" and len(seen) == 2
    call, seen = flaky(urllib.error.HTTPError("u", 404, "gone", {}, None), 5)
    with pytest.raises(urllib.error.HTTPError):
        extract.with_retries(call, sleep=lambda s: None)
    assert len(seen) == 1
    call, seen = flaky(urllib.error.URLError("down"), 99)
    with pytest.raises(urllib.error.URLError):
        extract.with_retries(call, sleep=lambda s: None)
    assert len(seen) == len(extract.WAITS) + 1


# Faults an audit got past the first set of checks.

def fact_of(held, name="fact_square_metre_prices.csv"):
    return pd.read_csv(held / "gold" / name, dtype={"area_code": str, "property_code": str})


def quarters(fact):
    return fact.year * 4 + fact.quarter - 1


def areas_of(fact):
    return {"fact_square_metre_prices.csv": set(fact.area_code)}


def check(fact):
    checks.tables({"fact_square_metre_prices.csv": fact}, areas_of(fact))


def test_a_mostly_blank_new_quarter_is_refused(held):
    fact = fact_of(held)
    newest = quarters(fact) == quarters(fact).max()
    fact.loc[newest & ~fact.area_code.isin(["000", "101"]), "price_per_m2"] = None
    with pytest.raises(checks.Refused, match="only .* price_per_m2"):
        check(fact)


def test_prices_that_triple_are_refused(held):
    old = fact_of(held)
    new = old.copy()
    recent = quarters(new) > quarters(new).max() - 4
    new.loc[recent, "price_per_m2"] *= 3
    with pytest.raises(checks.Refused, match="recent price_per_m2"):
        checks.compare("fact_square_metre_prices.csv", old, new, accept_revisions=False)
    jump = old.copy()
    jump.loc[quarters(jump) == quarters(jump).max(), "price_per_m2"] *= 3
    with pytest.raises(checks.Refused, match="moved more than"):
        check(jump)


def test_one_area_with_its_history_rewritten_is_refused(held):
    old = fact_of(held)
    new = old.copy()
    new.loc[new.area_code == "101", "price_per_m2"] *= 2
    with pytest.raises(checks.Refused, match="area 101"):
        checks.compare("fact_square_metre_prices.csv", old, new, accept_revisions=False)
    checks.compare("fact_square_metre_prices.csv", old, new, accept_revisions=True)


def without_newest(text):
    lines = text.splitlines(keepends=True)
    newest = max(line.split(";")[-2] for line in lines[1:])
    return "".join([lines[0], *[ln for ln in lines[1:] if ln.split(";")[-2] != newest]])


def test_a_quarter_with_a_whole_table_missing_waits(tmp_path):
    earlier = edit("ej56.csv", without_newest)
    earlier["ejen77.csv"] = without_newest(earlier["ejen77.csv"])
    pipeline.run(tmp_path, Fake(earlier))
    before = checksums(tmp_path)
    # The price index for the new quarter is out; the table of sales is not.
    half = edit("ejen77.csv", without_newest)
    result = pipeline.run(tmp_path, Fake(half, stamp="2027-03-01T08:00:00"))
    assert result.startswith("waiting:")
    after = checksums(tmp_path)
    # Nothing is published: gold and silver, with the release dates, stay as they were ...
    assert {k: v for k, v in after.items() if not k.startswith("bronze")} == {
        k: v for k, v in before.items() if not k.startswith("bronze")}
    # ... but what was downloaded is kept, so the next run does not fetch it again.
    assert after["bronze/ej56.csv"] != before["bronze/ej56.csv"]
    again = Fake(half, stamp="2027-03-01T08:00:00")
    assert pipeline.run(tmp_path, again).startswith("waiting:")
    assert again.downloads == 0
    assert pipeline.run(tmp_path, Fake(stamp="2027-03-02T08:00:00")).startswith("published")


@pytest.mark.parametrize("name", ["fact_square_metre_prices.csv", "fact_housing_prices.csv"])
def test_no_real_quarter_since_2006_would_have_been_stopped(held, name):
    fact = fact_of(held, name)
    for end in range(2006 * 4, int(quarters(fact).max()) + 1):
        past = fact[quarters(fact) <= end]
        checks.tables({name: past}, {name: set(past.area_code)})


def test_running_out_of_time_while_publishing_leaves_everything_as_it_was(held, monkeypatch):
    before, real_replace, calls = checksums(held), os.replace, []

    def slow_on_the_fifth(source, target):
        calls.append(target)
        if len(calls) == 5:
            pipeline._time_up()
        real_replace(source, target)

    monkeypatch.setattr(pipeline.os, "replace", slow_on_the_fifth)
    changed = edit("ej56.csv", lambda t: t.replace(";40.5", ";40.6", 1))
    with pytest.raises(pipeline.TimeUp):
        pipeline.run(held, Fake(changed, stamp="2027-03-01T08:00:00"))
    assert checksums(held) == before


# --- fetching only what changed ------------------------------------------------------------

def test_every_file_has_a_declared_source():
    assert set(extract.requests()) == set(checks.EXPECTED)


def test_only_what_changed_is_downloaded(held):
    source = Fake()
    releases = source.releases()
    releases["table_updated"]["PRIS01"] = "2026-12-10T08:00:00"
    source.releases = lambda: releases
    assert pipeline.run(held, source).startswith("published")
    # The classification is small and comes with any download.
    assert source.asked == [["nuts_v1_2007_dk.csv", "pris01.csv"]]


def test_a_changed_question_is_asked_again_although_nothing_was_released(held, monkeypatch):
    table, selection = context.QUERIES["afstb4.csv"]
    monkeypatch.setitem(context.QUERIES, "afstb4.csv", (table, {**selection, "KØN": ["*"]}))
    source = Fake()
    pipeline.run(held, source)
    assert source.asked == [["afstb4.csv", "nuts_v1_2007_dk.csv"]]


def test_a_held_file_that_was_damaged_is_fetched_again(held):
    (held / "bronze/aup01.csv").write_text("gone")
    source = Fake()
    assert pipeline.run(held, source).startswith("published")
    assert "aup01.csv" in source.asked[0] and "pris01.csv" not in source.asked[0]
    assert (held / "bronze/aup01.csv").read_bytes() == REAL["aup01.csv"].encode("utf-8")


# --- a source that goes quiet --------------------------------------------------------------

def test_a_source_that_has_stopped_releasing_is_named():
    releases = Fake().releases()
    today = dt.date(2026, 12, 11)
    assert checks.overdue(releases, today) == []
    releases["table_updated"]["PRIS01"] = "2026-08-01T08:00:00"  # monthly
    releases["table_updated"]["INDKP106"] = "2026-08-01T08:00:00"  # yearly: not yet due
    assert [name for name, _ in checks.overdue(releases, today)] == ["PRIS01"]


def test_every_source_has_a_stated_rhythm():
    assert set(checks.RHYTHM) == {"EJ56", "EJEN77", "finans_danmark", *context.TABLES,
                                  "POSTNR2", "SOGN1", "BY1", "KMGALDER", "KMSTA005",
                                  "KMST007A", "KMSTA009", "DMI", "ENERGINET"}


AFTER = "2027-03-01T08:00:00"


class EnerginetWentBack(Fake):
    """Energinet offers an older month than the one held, as it did on 18 December 2026."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        header, *rows = self.files[weather.POWER_FILE].strip().split("\n")
        older = [";".join(["2025-01-01", *row.split(";")[1:]]) for row in rows]
        self.files[weather.POWER_FILE] = "\n".join([header, *older]) + "\n"

    def releases(self):
        found = super().releases()
        found["table_updated"]["ENERGINET"] = "2025-01-01"
        return found


def power_held(root):
    sources = json.loads((root / "gold/sources.json").read_text(encoding="utf-8"))
    return (root / "bronze" / weather.POWER_FILE).read_bytes(), sources["table_updated"]["ENERGINET"]


@pytest.mark.parametrize("force", [False, True])
def test_an_older_energinet_month_is_left_alone_and_holds_nothing_back(held, force, capsys):
    before = power_held(held)
    pipeline.run(held, EnerginetWentBack(stamp=AFTER), force=force)
    assert power_held(held) == before
    assert json.loads((held / "gold/sources.json").read_text(encoding="utf-8"))["table_updated"]["EJ56"] == AFTER
    assert "Energinet shows an older month" in capsys.readouterr().out


def test_accepting_older_releases_still_keeps_the_newer_energinet_month(held):
    before = power_held(held)
    pipeline.run(held, EnerginetWentBack(stamp=AFTER), force=True, accept=("older-release",))
    assert power_held(held) == before
