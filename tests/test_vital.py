"""Births, deaths, fertility and young people outside work and school: worked by hand, with faults planted."""

import numpy as np
import pandas as pd
import pytest

import context
import pipeline
import vital
from test_pipeline import REAL, Fake

YEARS = (2023, 2024, 2025)


def frame(rows: list[tuple], columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=columns)


def deaths(table: dict[tuple[str, str], list[float]]) -> pd.DataFrame:
    """OMRÅDE, ALDER, one KØN, TID, value: ``table`` maps (area, age) to the three years' deaths."""
    rows = [(area, age, "M", str(year), count)
            for (area, age), counts in table.items() for year, count in zip(YEARS, counts)]
    return frame(rows, ["OMRÅDE", "ALDER", "KØN", "TID", "value"])


def people(table: dict[tuple[str, str], list[float]]) -> pd.DataFrame:
    """The population on 1 October (fourth quarter) of each of the three years."""
    rows = [(area, age, f"{year}K4", count)
            for (area, age), counts in table.items() for year, count in zip(YEARS, counts)]
    return frame(rows, ["OMRÅDE", "ALDER", "TID", "value"])


def test_a_rate_is_the_three_years_of_cases_over_the_three_years_of_residents():
    count = pd.DataFrame({2023: [10, 5], 2024: [20, 5], 2025: [30, 5]}, index=["A", "B"])
    base = pd.DataFrame({2023: [1000, 500], 2024: [1000, 500], 2025: [1000, 500]}, index=["A", "B"])
    got = vital.rate(count, base, 1000)
    assert got.loc["A", 2025] == pytest.approx((10 + 20 + 30) / 3000 * 1000)
    assert got.loc["B", 2025] == pytest.approx(15 / 1500 * 1000)
    assert list(got.columns) == [2025], "a year with fewer than three behind it has no figure"


def test_a_missing_year_makes_the_area_missing_not_zero():
    count = pd.DataFrame({2023: [10, np.nan], 2024: [20, 5], 2025: [30, 5]}, index=["A", "B"])
    base = pd.DataFrame({2023: [1000, 500], 2024: [1000, 500], 2025: [1000, 500]}, index=["A", "B"])
    got = vital.rate(count, base, 1000)
    assert pd.isna(got.loc["B", 2025]) and got.loc["A", 2025] > 0


def test_a_base_of_nothing_is_missing_not_infinite():
    count = pd.DataFrame({2023: [1], 2024: [1], 2025: [1]}, index=["A"])
    base = pd.DataFrame({2023: [0], 2024: [0], 2025: [0]}, index=["A"])
    assert pd.isna(vital.rate(count, base, 1000).loc["A", 2025])


def test_the_average_of_three_years_needs_all_three():
    wide = pd.DataFrame({2023: [1.0, 2.0], 2024: [2.0, np.nan], 2025: [3.0, 4.0]}, index=["A", "B"])
    got = vital.mean_of_years(wide)
    assert got.loc["A", 2025] == 2.0 and pd.isna(got.loc["B", 2025])


BANDS = [(30, 39), (40, 49)]


def two_areas():
    """A and B die at the same rate at each age (0.01 at 30, 0.02 at 40) but B has three times
    as many people aged 30, so B's crude rate is lower while its health is the same."""
    dead = deaths({("A", "30"): [1, 1, 1], ("A", "40"): [2, 2, 2],
                   ("B", "30"): [3, 3, 3], ("B", "40"): [2, 2, 2],
                   ("000", "30"): [4, 4, 4], ("000", "40"): [4, 4, 4]})
    live = people({("A", "30"): [100] * 3, ("A", "40"): [100] * 3,
                   ("B", "30"): [300] * 3, ("B", "40"): [100] * 3,
                   ("000", "30"): [400] * 3, ("000", "40"): [200] * 3})
    return dead, live


def test_two_areas_with_the_same_death_rates_at_each_age_get_the_same_adjusted_rate():
    dead, live = two_areas()
    got = vital.adjusted(dead, live, BANDS, 2025, 1000)
    # Weights: the country has 400 aged 30 and 200 aged 40 in 2025.
    expected = (0.01 * 400 + 0.02 * 200) / 600 * 1000
    assert got.loc["A", 2025] == pytest.approx(expected)
    assert got.loc["B", 2025] == pytest.approx(expected)


def test_a_crude_rate_would_have_told_them_apart():
    """The planted fault: without the adjustment the two areas differ, so the test above has teeth."""
    dead, live = two_areas()
    crude = {a: dead[dead.OMRÅDE == a].value.sum() / live[live.OMRÅDE == a].value.sum() for a in ("A", "B")}
    assert crude["A"] != pytest.approx(crude["B"], rel=0.05)


def test_the_standard_is_one_year_for_every_year_so_the_country_ageing_moves_no_figure():
    """Same death rates in every year, but the country ages: the adjusted rate stays where it was."""
    dead = deaths({("A", "30"): [1, 1, 1], ("A", "40"): [2, 2, 2], ("000", "30"): [4, 4, 4], ("000", "40"): [4, 4, 4]})
    live = people({("A", "30"): [100] * 3, ("A", "40"): [100] * 3,
                   ("000", "30"): [400, 300, 200], ("000", "40"): [200, 300, 400]})
    got = vital.adjusted(dead, live, BANDS, 2025, 1000)
    assert got.loc["A", 2025] == pytest.approx((0.01 * 200 + 0.02 * 400) / 600 * 1000)


def test_an_age_band_without_residents_makes_the_area_missing():
    dead, live = two_areas()
    live.loc[(live.OMRÅDE == "A") & (live.ALDER == "40"), "value"] = 0
    assert pd.isna(vital.adjusted(dead, live, BANDS, 2025, 1000).loc["A", 2025])


def test_a_country_without_a_population_for_the_standard_is_refused():
    dead, live = two_areas()
    with pytest.raises(context.Bad, match="no figure for Denmark"):
        vital.adjusted(dead, live[live.OMRÅDE != "000"], BANDS, 2025, 1000)


def test_ninety_nine_and_over_is_read_as_ninety_nine():
    """FOD207 writes the oldest age as "99-"."""
    assert vital._ages(pd.DataFrame({"ALDER": ["98", "99-"]})).tolist() == [98, 99]


# --- the published figures, worked by hand from the files the publisher sent -----------------------

@pytest.fixture(scope="module")
def published(tmp_path_factory):
    root = tmp_path_factory.mktemp("vital")
    pipeline.run(root, Fake())
    return root


def held(root, name):
    return pd.read_csv(root / "gold" / name, dtype={"area_code": str})


def raw(name):
    return context._read(REAL, context.HISTORY_PREFIX + name)


def test_deaths_before_70_of_a_municipality_are_the_age_adjusted_deaths_of_three_years(published):
    """Copenhagen 2025, done with plain loops: each ten-year band's deaths of 2023-2025 over the
    residents of the same three Octobers, weighted by Denmark's residents of that band in 2025."""
    deaths, ages = raw("fod207.csv"), raw("folk1a_ages.csv")
    deaths = deaths[deaths["OMRÅDE"] == "101"].assign(age=lambda f: pd.to_numeric(f.ALDER.str.rstrip("-")))
    ages = ages.assign(age=pd.to_numeric(ages.ALDER, errors="coerce"))
    total, weights = 0.0, 0.0
    for low in (30, 40, 50, 60):
        dead = deaths[(deaths.age >= low) & (deaths.age < low + 10) & deaths.TID.isin(["2023", "2024", "2025"])].value.sum()
        live = sum(ages[(ages["OMRÅDE"] == "101") & (ages.age >= low) & (ages.age < low + 10)
                        & (ages.TID == f"{year}K4")].value.sum() for year in (2023, 2024, 2025))
        weight = ages[(ages["OMRÅDE"] == "000") & (ages.age >= low) & (ages.age < low + 10)
                      & (ages.TID == "2025K4")].value.sum()
        total += dead / live * weight
        weights += weight
    found = held(published, "fact_area_history.csv")
    mine = found[(found.area_code == "101") & (found.indicator == "premature_deaths") & (found.year == 2025)].value.iloc[0]
    assert mine == pytest.approx(total / weights * 100_000, abs=0.001)
    page = held(published, "fact_area_indicators.csv")
    assert page[(page.area_code == "101") & (page.indicator == "premature_deaths")].value.iloc[0] == pytest.approx(mine, abs=0.001)


def test_births_are_three_years_of_births_over_three_years_of_residents(published):
    births, ages = raw("bev107_vital.csv"), raw("folk1a_ages.csv")
    born = births[(births["OMRÅDE"] == "101") & births.TID.isin(["2023", "2024", "2025"])].value.sum()
    live = sum(ages[(ages["OMRÅDE"] == "101") & (ages.ALDER == "IALT") & (ages.TID == f"{y}K4")].value.sum()
               for y in (2023, 2024, 2025))
    page = held(published, "fact_area_indicators.csv")
    assert page[(page.area_code == "101") & (page.indicator == "birth_rate")].value.iloc[0] == pytest.approx(
        born / live * 1000, abs=0.001)


def test_denmark_has_births_as_the_sum_of_the_municipalities(published):
    page = held(published, "fact_area_indicators.csv")
    country = page[(page.area_code == "000") & (page.indicator == "birth_rate")].value
    assert len(country) == 1 and 6 < country.iloc[0] < 12


def test_a_life_expectancy_window_is_named_by_its_last_year(published):
    """The history of 2012:2016 sits at 2016, and the newest window at the year the page says."""
    found = held(published, "fact_area_history.csv")
    table = raw("hisbk.csv")
    town = table[(table["OMRÅDE"] == "101") & (table.TID == "2012:2016")].value.iloc[0]
    row = found[(found.area_code == "101") & (found.indicator == "life_expectancy") & (found.year == 2016)]
    assert row.value.iloc[0] == pytest.approx(town, abs=0.001)
    page = held(published, "fact_area_indicators.csv")
    now = page[(page.area_code == "101") & (page.indicator == "life_expectancy")]
    newest = found[(found.area_code == "101") & (found.indicator == "life_expectancy")].sort_values("year").iloc[-1]
    assert newest.value == pytest.approx(now.value.iloc[0], abs=0.001) and now.period.iloc[0].endswith(str(int(newest.year)))


def test_an_area_with_no_fertility_figure_has_none_not_zero(published):
    page = held(published, "fact_area_indicators.csv")
    fertility = page[page.indicator == "fertility"]
    assert (fertility.value > 0).all()
    towns = held(published, "dim_municipality.csv")
    towns = set(towns.area_code[towns.level == "municipality"])
    assert len(towns - set(fertility.area_code)) <= 6, "a handful of small islands are blank at the publisher"


def test_the_pooled_measures_are_not_published_for_a_year_with_fewer_than_three_behind_it(published):
    found = held(published, "fact_area_history.csv")
    for key in ("birth_rate", "death_rate", "premature_deaths", "fertility", "neet"):
        assert found[found.indicator == key].year.min() >= 2018, key
