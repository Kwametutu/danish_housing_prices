"""The figures about people, money, safety, schools and nature, with faults planted."""

import pandas as pd
import pytest

import checks
import context
import pipeline
from test_pipeline import REAL, Fake, checksums

MUNICIPALITIES = 56  # 46 east of the Great Belt and 10 on Funen


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    root = tmp_path_factory.mktemp("context")
    pipeline.run(root, Fake())
    return root


def areas(root):
    return pd.read_csv(root / "gold/fact_area_indicators.csv", dtype={"area_code": str})


def value(frame, area, indicator):
    return frame[(frame.area_code == area) & (frame.indicator == indicator)].value.iloc[0]


def test_every_indicator_is_published_for_the_municipalities(published):
    frame = areas(published)
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    towns = set(towns.area_code[towns.level == "municipality"])
    assert len(towns) == MUNICIPALITIES
    for i in context.INDICATORS:
        found = len(towns & set(frame.area_code[frame.indicator == i.key]))
        assert found >= i.covers * MUNICIPALITIES, i.key


def test_figures_agree_with_the_publisher_files(published):
    frame = areas(published)
    ages = context._read(REAL, "folk1a_ages.csv")
    copenhagen = ages[ages["OMRÅDE"] == "101"]
    people = copenhagen[copenhagen.ALDER == "IALT"].value.iloc[0]
    assert value(frame, "101", "population") == people
    older = copenhagen[pd.to_numeric(copenhagen.ALDER, errors="coerce") >= 65].value.sum()
    assert value(frame, "101", "over_65") == pytest.approx(older / people * 100, abs=0.001)
    crime = context._read(REAL, "straf11.csv")
    year = crime[(crime["OMRÅDE"] == "101") & (crime["OVERTRÆD"] == "TOT")]
    assert len(year) == 4
    assert value(frame, "101", "crime") == pytest.approx(year.value.sum() / people * 1000, abs=0.001)


def test_a_zero_that_means_not_applicable_is_left_out(published):
    frame = areas(published)
    assert not ((frame.area_code == "084") & (frame.indicator == "municipal_tax")).any()
    assert not (frame.value[frame.indicator.isin(context.NEVER_ZERO)] == 0).any()


def test_the_latest_rates_and_inflation_are_there(published):
    economy = pd.read_csv(published / "gold/fact_economy.csv")
    assert set(economy.series) == set(context.SERIES)
    assert not economy.duplicated(["series", "month"]).any()


@pytest.mark.parametrize("name, change, reason", [
    ("aup01.csv", lambda t: "<html>busy</html>", "aup01.csv"),
    ("indkp106.csv", lambda t: t.replace("INDHOLD", "VALUE", 1), "INDHOLD"),
    ("afstb4.csv", lambda t: "\n".join(t.splitlines()[:20]) + "\n", "commute"),
    # Income given in thousands instead of kroner.
    ("indkp106.csv", lambda t: "\n".join(
        [t.splitlines()[0], *[";".join([*p[:-1], p[-1][:-3] or "0"]) for p in
                              (line.split(";") for line in t.splitlines()[1:])]]) + "\n", "income"),
])
def test_a_faulty_answer_stops_the_run(published, tmp_path, name, change, reason):
    import shutil

    root = tmp_path / "data"
    shutil.copytree(published, root)
    before = checksums(root)
    with pytest.raises(checks.Refused, match=reason):
        pipeline.run(root, Fake({**REAL, name: change(REAL[name])}, stamp="2027-03-01T08:00:00"))
    assert checksums(root) == before


def test_figures_never_move_back_in_time(published):
    frame = areas(published)
    economy = pd.read_csv(published / "gold/fact_economy.csv")
    older = frame.copy()
    older.loc[older.indicator == "income", "period"] = "2019"
    with pytest.raises(context.Bad, match="older"):
        context.compare(frame, older, economy, economy)
    short = economy[~((economy.series == "inflation") & (economy.month == economy.month.max()))]
    with pytest.raises(context.Bad, match="inflation"):
        context.compare(frame, frame, economy, short)


# --- tax rates over time -------------------------------------------------------------------

def taxes(root):
    return pd.read_csv(root / "gold/fact_tax_rates.csv", dtype={"area_code": str})


def test_every_municipality_has_its_tax_rates_for_every_year(published):
    frame = taxes(published)
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    years = set(range(2007, frame.year.max() + 1))
    for town in towns.area_code[towns.level == "municipality"]:
        for tax in ("land", "municipal"):
            found = set(frame.year[(frame.area_code == town) & (frame.tax == tax)])
            assert found == years, (town, tax)


def test_tax_rates_agree_with_the_publisher_file(published):
    frame = taxes(published)
    raw = context._read(REAL, "pskat.csv")
    for code, tax in (("GRUND", "land"), ("KOM", "municipal")):
        for year in ("2007", "2023", "2024"):
            theirs = raw[(raw["OMRÅDE"] == "101") & (raw.SKATPCT == code) & (raw.TID == year)]
            ours = frame[(frame.area_code == "101") & (frame.tax == tax) & (frame.year == int(year))]
            assert ours.rate.iloc[0] == theirs.value.iloc[0]


def test_a_year_with_no_rate_is_left_out_never_published_as_zero(published):
    assert (taxes(published).rate > 0).all()


def test_the_current_tax_rate_is_the_newest_year(published):
    frame, history = areas(published), taxes(published)
    newest = history[(history.area_code == "370") & (history.tax == "land")].sort_values("year")
    assert value(frame, "370", "land_tax") == newest.rate.iloc[-1]
    assert frame.period[frame.indicator == "land_tax"].iloc[0] == str(history.year.max())


def test_a_tax_history_with_a_year_missing_stops_the_run(published, tmp_path):
    import shutil

    root = tmp_path / "data"
    shutil.copytree(published, root)
    before = checksums(root)
    cut = "\n".join(line for line in REAL["pskat.csv"].splitlines() if ";2015;" not in line) + "\n"
    with pytest.raises(checks.Refused, match="tax"):
        pipeline.run(root, Fake({**REAL, "pskat.csv": cut}, stamp="2027-03-01T08:00:00"))
    assert checksums(root) == before


def test_rewritten_tax_history_is_refused(published):
    held = taxes(published)
    changed = held.copy()
    changed.loc[changed.year == 2012, "rate"] += 1
    with pytest.raises(context.Bad, match="tax"):
        context.compare_taxes(held, changed)
    context.compare_taxes(held, held)


# --- the homes and the doctor --------------------------------------------------------------

def test_heating_and_home_age_are_shares_of_the_homes_lived_in(published):
    frame = areas(published)
    heating = context._read(REAL, "bol102_heating.csv")
    mine = heating[heating["AMT"] == "101"]
    expected = mine[mine.OPVARMNING == "FJ"].value.sum() / mine.value.sum() * 100
    assert value(frame, "101", "district_heating") == pytest.approx(expected, abs=0.001)
    assert 0 <= value(frame, "101", "old_homes") <= 100
    assert value(frame, "101", "gp_distance") > 0
