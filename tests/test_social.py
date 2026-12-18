"""A table published at the municipal elections (every fourth year) is not missing the years between them."""

import pandas as pd
import pytest

import context


def frame(years):
    return pd.DataFrame({"TID": years, "value": 1.0})


def test_election_years_with_nothing_between_them_pass():
    context._check_periods(frame(["2017", "2021", "2025"]), "history_ligedi2.csv", [">=2017"])


def test_a_missing_election_is_refused():
    with pytest.raises(context.Bad, match="2021"):
        context._check_periods(frame(["2017", "2025"]), "history_ligedi2.csv", [">=2017"])


def test_every_other_table_still_needs_every_year():
    with pytest.raises(context.Bad, match="2018"):
        context._check_periods(frame(["2017", "2021"]), "history_hisbk.csv", [">=2017"])


# ---- the measures, worked by hand on small tables ----------------------------------------------------

import numpy as np

import social


def table(rows, area="OMRÅDE", **fixed):
    """rows: (area, year, value, {column: code})."""
    return pd.DataFrame([{area: a, "TID": str(y), "value": v, **extra, **fixed} for a, y, v, extra in rows])


def ages_frame(adults_each=100, total=1000, years=(2024, 2025)):
    rows = []
    for y in years:
        rows.append(("101", f"{y}K4", total, {"ALDER": "IALT"}))
        for age in range(17, 65):
            rows.append(("101", f"{y}K4", adults_each / 48, {"ALDER": str(age)}))
    return pd.DataFrame([{"OMRÅDE": a, "TID": t, "value": v, **e} for a, t, v, e in rows])


def frames(**over):
    base = {
        "employment": table([("101", 2025, 70.0, {"KØN": "M"}), ("101", 2025, 64.0, {"KØN": "K"}),
                             ("101", 2025, 67.0, {"KØN": "TOT"})]),
        "income_sex": table([("101", 2025, 400.0, {"KOEN": "M"}), ("101", 2025, 300.0, {"KOEN": "K"})]),
        "women": table([("101", 2025, 40.0, {})], area="KOMK"),
        "cash": table([("101", 2025, 5.0, {})]),
        "negative_wealth": table([("101", 2025, 8.0, {})], area="KOMGRP"),
        "wealth": table([("101", 2025, 900_000.0, {})], area="KOMGRP"),
        "support": table([("101", 2025, 4.0, {})]),
        "immigrants": table([("101", 2026, 150.0, {})]),
    }
    return base | over


def test_the_employment_gap_is_the_unsigned_difference_in_points():
    out = social.measures(frames(), ages_frame())
    assert out["gender_employment_gap"].loc["101", 2025] == pytest.approx(6.0)
    swapped = frames(employment=table([("101", 2025, 64.0, {"KØN": "M"}), ("101", 2025, 70.0, {"KØN": "K"}),
                                        ("101", 2025, 67.0, {"KØN": "TOT"})]))
    assert social.measures(swapped, ages_frame())["gender_employment_gap"].loc["101", 2025] == pytest.approx(6.0)


def test_the_income_gap_is_a_share_of_mens_income():
    # (400 - 300) / 400 = 25%
    assert social.measures(frames(), ages_frame())["gender_income_gap"].loc["101", 2025] == pytest.approx(25.0)


def test_cash_benefits_are_per_1000_adults_of_working_age():
    # 5 persons over 100 adults aged 17-64 is 50 per 1,000
    assert social.measures(frames(), ages_frame())["cash_benefit_share"].loc["101", 2025] == pytest.approx(50.0)


def test_immigrants_of_1_january_are_set_against_the_year_before():
    # 150 on 1 January 2026 over 1,000 residents on 1 October 2025 is 15%, and the year named is 2025
    out = social.measures(frames(), ages_frame())["immigrants"]
    assert list(out.columns) == [2025] and out.loc["101", 2025] == pytest.approx(15.0)


def test_wealth_is_in_thousand_kroner():
    assert social.measures(frames(), ages_frame())["median_wealth"].loc["101", 2025] == pytest.approx(900.0)


def test_a_missing_part_leaves_the_measure_missing_not_zero():
    gone = frames(employment=table([("101", 2025, 70.0, {"KØN": "M"}), ("101", 2025, np.nan, {"KØN": "K"}),
                                    ("101", 2025, 67.0, {"KØN": "TOT"})]))
    assert np.isnan(social.measures(gone, ages_frame())["gender_employment_gap"].loc["101", 2025])


def test_latest_takes_the_newest_year_of_each_measure():
    both = frames(cash=table([("101", 2024, 4.0, {}), ("101", 2025, 5.0, {})]))
    assert social.latest(both, ages_frame())["cash_benefit_share"]["101"] == pytest.approx(50.0)


def test_a_planted_fault_is_seen_the_cash_rate_is_not_per_resident():
    per_resident = 5.0 / 1000 * 1000
    assert per_resident != pytest.approx(social.measures(frames(), ages_frame())["cash_benefit_share"].loc["101", 2025])


# ---- the shipped tables --------------------------------------------------------------------------------

GOLD = "data/gold/"


def shipped(key, code):
    a = pd.read_csv(GOLD + "fact_area_indicators.csv", dtype={"area_code": str})
    return float(a[(a.indicator == key) & (a.area_code == code)].value.iloc[0])


def raw(name, **where):
    frame = pd.read_csv(f"data/bronze/{name}.csv", sep=";", dtype=str)
    for column, value in where.items():
        frame = frame[frame[column] == value]
    return frame


def test_copenhagens_figures_are_the_publishers_with_the_arithmetic_done_by_hand():
    employed = raw("ras200", OMRÅDE="101", BEREGNING="BFK")
    m = float(employed[employed.KØN == "M"].INDHOLD.iloc[0]); k = float(employed[employed.KØN == "K"].INDHOLD.iloc[0])
    assert shipped("gender_employment_gap", "101") == pytest.approx(abs(m - k), abs=0.001)
    pay = raw("indkp106_sex", OMRÅDE="101")
    pm = float(pay[pay.KOEN == "M"].INDHOLD.iloc[0]); pk = float(pay[pay.KOEN == "K"].INDHOLD.iloc[0])
    assert shipped("gender_income_gap", "101") == pytest.approx(abs(pm - pk) / pm * 100, abs=0.001)
    assert shipped("negative_wealth", "101") == pytest.approx(float(raw("laby14", KOMGRP="101").INDHOLD.iloc[0]))
    assert shipped("median_wealth", "101") == pytest.approx(float(raw("laby11", KOMGRP="101").INDHOLD.iloc[0]) / 1000, abs=0.001)


def test_the_shipped_gaps_are_never_negative_and_the_shares_stay_between_0_and_100():
    a = pd.read_csv(GOLD + "fact_area_indicators.csv", dtype={"area_code": str})
    for key in ("gender_employment_gap", "gender_income_gap"):
        assert (a[a.indicator == key].value >= 0).all()
    for key in ("employment_rate", "women_elected", "negative_wealth", "children_support", "immigrants"):
        assert a[a.indicator == key].value.between(0, 100).all()


def test_the_new_goals_are_scored_and_the_unscored_have_their_reason():
    dim = pd.read_csv(GOLD + "dim_sdg_indicator.csv")
    used = dim[dim.status == "used"].groupby("goal").key.count()
    assert used[1] >= 3 and used[5] >= 3
    why = dim[dim.key.isin(["median_wealth", "children_support", "immigrants"])]
    assert set(why.status) == {"not used"} and why.reason.str.len().min() > 20


def test_the_election_series_has_one_point_per_election():
    h = pd.read_csv(GOLD + "fact_area_history.csv", dtype={"area_code": str})
    assert sorted(h[h.indicator == "women_elected"].year.unique()) == [2017, 2021, 2025]
