"""Faults a fresh audit planted that were published unnoticed. Each must now be refused."""

import io
from pathlib import Path

import pandas as pd
import pytest

import checks
import context
import extract
import pipeline
from test_pipeline import REAL, Fake, checksums, edit, first, held, refused  # noqa: F401


def rows(text: str, change) -> str:
    """The CSV answer after ``change`` has been applied to its table."""
    frame = pd.read_csv(io.StringIO(text.lstrip("﻿")), sep=";", dtype=str)
    return change(frame).to_csv(sep=";", index=False, lineterminator="\n")


def number(frame, where, how):
    """Apply ``how`` to the figures in the rows picked by ``where``."""
    cells = pd.to_numeric(frame.INDHOLD[where], errors="coerce")
    frame.loc[where, "INDHOLD"] = [".." if pd.isna(v) else f"{how(v):g}" for v in cells]
    return frame


# --- part of an answer is missing --------------------------------------------------------

@pytest.mark.parametrize("name, keep, why", [
    ("hfudd11.csv", lambda f: f.HFUDD != "H70", "missing HFUDD H70"),
    ("straf11.csv", lambda f: f.TID == f.TID.max(), "1 periods, not the 4"),
    ("aup01.csv", lambda f: f.TID == f.TID.max(), "1 periods, not the 12"),
    ("bev107.csv", lambda f: f["KØN"] != "K", "missing KØN K"),
    ("folk1a_ages.csv", lambda f: ~((f["OMRÅDE"] == "461") & (f.ALDER == "80")), "rows missing"),
])
def test_an_answer_with_part_missing_is_refused(held, name, keep, why):  # noqa: F811
    refused(held, edit(name, lambda t: rows(t, lambda f: f[keep(f)])), why)


@pytest.mark.parametrize("name, column, code", [
    ("folk1a_ages.csv", "ALDER", "80"),
    ("bol102_age.csv", "OPFØRELSESÅR", None),
])
def test_a_category_that_vanishes_from_an_answer_is_refused(held, name, column, code):  # noqa: F811
    def drop(frame):
        gone = code or sorted(frame[column].unique())[0]
        return frame[frame[column] != gone]

    refused(held, edit(name, lambda t: rows(t, drop)), "no longer holds")


# --- the numbers changed -------------------------------------------------------------------

def test_a_rewritten_inflation_history_is_refused(held):  # noqa: F811
    double = lambda f: number(f, f.ENHED == "300", lambda v: v * 2)
    refused(held, edit("pris01.csv", lambda t: rows(t, double)), "inflation")


def test_a_shifted_policy_rate_is_refused(held):  # noqa: F811
    shift = lambda f: number(f, f.TID.notna(), lambda v: v + 3)
    refused(held, edit("dnrentm.csv", lambda t: rows(t, shift)), "policy_rate")


def test_tripled_incomes_are_refused(held):  # noqa: F811
    triple = lambda f: number(f, f.TID.notna(), lambda v: v * 3)
    refused(held, edit("indkp106.csv", lambda t: rows(t, triple)), "income")


def test_a_changed_tax_rate_needs_a_person(held):  # noqa: F811
    def raise_one(frame):
        where = (frame["OMRÅDE"] == "101") & (frame.SKATPCT == "GRUND") & (frame.TID == frame.TID.max())
        return number(frame, where, lambda v: v * 1.5)

    files = edit("pskat.csv", lambda t: rows(t, raise_one))
    refused(held, files, "tax history rewritten")
    pipeline.run(held, Fake(files, stamp="2027-03-01T08:00:00"), accept_revisions=True)
    listed = pd.read_csv(held / "gold" / "revisions.csv", dtype={"area_code": str})
    change = listed[(listed.table == pipeline.TAX_RATES) & (listed.area_code == "101")]
    assert len(change) == 1 and change.new.iloc[0] == pytest.approx(change.old.iloc[0] * 1.5)


def test_a_small_revision_of_the_rates_is_published_and_listed(held):  # noqa: F811
    def nudge(frame):
        where = (frame.RENTFIX == "ALLE") & (frame.TID == sorted(frame.TID.unique())[-30])
        return number(frame, where, lambda v: v + 0.1)

    pipeline.run(held, Fake(edit("dnrnuri.csv", lambda t: rows(t, nudge)),
                            stamp="2027-03-01T08:00:00"))
    listed = pd.read_csv(held / "gold" / "revisions.csv")
    assert (listed.table == pipeline.ECONOMY).sum() == 1


def test_a_wider_area_that_loses_its_figures_is_refused(held):  # noqa: F811
    blank = lambda f: f.assign(INDHOLD=f.INDHOLD.where(f["OMRÅDE"] != "05", ".."))
    refused(held, edit("indkp106.csv", lambda t: rows(t, blank)), "now missing")


# --- the publisher goes backwards, or the question changes ---------------------------------

def test_an_older_release_than_the_one_published_is_refused(held):  # noqa: F811
    before = checksums(held)
    with pytest.raises(checks.Refused, match="older release"):
        pipeline.run(held, Fake(stamp="2025-11-30T08:00:00"))
    assert checksums(held) == before


def test_changing_what_is_asked_of_finans_danmark_fetches_it_again(held, monkeypatch):  # noqa: F811
    monkeypatch.setitem(extract.FD_TABLES, "BM020", ("020", ("BEV20", "VM20BOL020", "UDBUD")))
    wanted = pipeline.outdated(held, Fake().releases())
    assert "bm020_1.px" in wanted and "bm010_1.px" not in wanted


def test_a_correction_to_one_finans_danmark_table_is_noticed(held):  # noqa: F811
    releases = Fake().releases()
    releases["finans_danmark_tables"] = {**releases["finans_danmark_tables"], "BM030": "2026-10-02"}
    assert "bm030_1.px" in pipeline.outdated(held, releases)


def test_a_new_column_is_reported():
    files = edit("afstb4.csv", lambda t: rows(t, lambda f: f.assign(EXTRA="x")))
    assert any("afstb4.csv" in w and "EXTRA" in w for w in context.unknown_columns(files))
    assert not context.unknown_columns(REAL)


def test_the_published_data_dictionary_matches_the_measures_in_the_code():
    """A reworded measure has to be published too (uv run python pipeline.py --offline)."""
    held = pd.read_csv(Path(__file__).parent.parent / "data/gold/dim_indicator.csv", dtype=str)
    now = context.dictionary().astype(str)
    pd.testing.assert_frame_equal(held, now, check_dtype=False)
