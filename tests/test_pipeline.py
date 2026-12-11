"""The refresh, offline, on the real downloaded files, with faults planted one at a time.

Check IDs (DP-...) are those of the pipeline checklist the project follows.
"""

import hashlib
import io
import os
import shutil
import urllib.error
from pathlib import Path

import pandas as pd
import pytest

import checks
import extract
import pipeline

REPO = Path(__file__).resolve().parent.parent
REAL = {p.name: p.read_text(encoding="utf-8") for p in (REPO / "data/bronze").iterdir()
        if p.suffix in (".csv", ".px")}


class Fake:
    """Stands in for the two publishers."""

    def __init__(self, files=None, stamp="2026-11-30T08:00:00"):
        self.files = dict(REAL if files is None else files)
        self.stamp = stamp
        self.downloads = 0

    def releases(self):
        return {"table_updated": {"EJ56": self.stamp, "EJEN77": self.stamp},
                "finans_danmark_released": "2026-09-18"}

    def download(self):
        self.downloads += 1
        return dict(self.files)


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
