"""Progress towards the goals: the four-arrow rule of the Sustainable Development Report 2024 (annex,
printed pp. 74-75), worked by hand on small series and then held against the shipped tables.

Hand-worked case used throughout: a measure scored 40 in 2018 and 60 in 2024. It gained 20 points in
6 years, 3.33 a year. Reaching 100 by 2030 from 40 in 2018 needs 60 points in 12 years, 5 a year. The
observed rate is 67% of the required one, so the arrow is "moderately improving".
"""

import numpy as np
import pandas as pd
import pytest

import sdg
import sdg_progress as sp
from weather import Bad


def test_the_hand_worked_case_is_moderately_improving():
    assert sp.rating(40, 60, 2018, 2024) == "improving"
    assert sp.required(40, 2018) == pytest.approx(5.0)


@pytest.mark.parametrize("start, end, arrow", [
    (40, 70, "on_track"),      # 5 a year is exactly the required rate
    (40, 72, "on_track"),      # faster than required
    (40, 59.9, "improving"),   # 3.32 a year: above half of 5, below 5
    (40, 55, "improving"),     # 2.5 a year: exactly half of the required rate counts as improving
    (40, 54.9, "stagnating"),  # just under half
    (40, 40, "stagnating"),    # no change
    (40, 39.9, "decreasing"),  # any fall
    (100, 100, "on_track"),    # already at the best level and still there
    (100, 90, "decreasing"),   # at the best level and falling
    (0, 100, "on_track"),
])
def test_the_four_arrows(start, end, arrow):
    assert sp.rating(start, end, 2018, 2024) == arrow


def test_a_missing_end_point_gives_no_arrow():
    assert sp.rating(40, np.nan, 2018, 2024) is None
    assert sp.rating(np.nan, 60, 2018, 2024) is None


def test_a_span_under_four_years_gives_no_arrow():
    assert sp.rating(40, 60, 2022, 2024) is None


def test_the_required_rate_runs_to_2030_from_the_first_year_of_the_series():
    assert sp.required(40, 2016) == pytest.approx(60 / 14)
    assert sp.required(40, 2018) == pytest.approx(60 / 12)


@pytest.mark.parametrize("ratings, goal", [
    (["on_track", "on_track", "on_track"], "on_track"),
    (["decreasing", "decreasing"], "decreasing"),
    (["on_track", "decreasing"], "improving"),      # mean of 3 and 0 is 1.5, rounded up
    (["stagnating", "improving"], "improving"),     # mean 1.5, rounded up
    (["stagnating", "stagnating", "improving"], "stagnating"),  # mean 1.33
])
def test_a_goal_takes_the_rounded_mean_of_its_measures(ratings, goal):
    assert sp.goal_rating(ratings) == goal


def test_a_goal_needs_two_measures_with_an_arrow():
    assert sp.goal_rating(["on_track"]) is None
    assert sp.goal_rating([]) is None


def history(values: dict[int, float], code="101", key="m") -> pd.DataFrame:
    return pd.DataFrame({"area_code": code, "indicator": key, "year": list(values), "value": list(values.values())})


def dim(key="m", goal=3, upper=100.0, lower=0.0) -> pd.DataFrame:
    return pd.DataFrame([{"key": key, "goal": goal, "status": "used", "better": "higher",
                          "upper_bound": upper, "lower_bound": lower}])


def test_the_scale_of_the_index_is_used_for_every_year():
    # Bounds 0 and 50: a value of 20 scores 40 and 30 scores 60, so this is the hand-worked case.
    table = sp.build(history({2018: 20, 2019: 22, 2024: 30}), dim(upper=50.0), {"101"})
    row = table[(table.level == "indicator") & (table.key == "m")].iloc[0]
    assert (row.start_score, row.end_score) == (40.0, 60.0)
    assert (row.start_year, row.end_year) == (2018, 2024)
    assert row.arrow == "improving"


def test_a_measure_where_lower_is_better_is_turned_round_by_its_bounds():
    # Bounds: 100 scores 0 and 50 scores 100, so 80 scores 40 and 70 scores 60.
    table = sp.build(history({2018: 80, 2024: 70}), dim(upper=50.0, lower=100.0), {"101"})
    row = table[table.level == "indicator"].iloc[0]
    assert (row.start_score, row.end_score) == (40.0, 60.0)


def test_a_municipality_missing_the_first_year_gets_no_arrow_not_a_shorter_window():
    both = pd.concat([history({2018: 20, 2024: 30}), history({2019: 20, 2024: 30}, code="102")])
    table = sp.build(both, dim(upper=50.0), {"101", "102"})
    assert set(table[table.level == "indicator"].area_code) == {"101"}


def test_only_municipalities_are_given_arrows():
    both = pd.concat([history({2018: 20, 2024: 30}), history({2018: 20, 2024: 30}, code="000")])
    table = sp.build(both, dim(upper=50.0), {"101"})
    assert set(table.area_code) == {"101"}


def test_a_goal_arrow_comes_from_its_measures_and_counts_them():
    frames = [history({2018: 20, 2024: 30}, key=k) for k in ("a", "b", "c")]
    table = sp.build(pd.concat(frames), pd.concat([dim(k, 3, upper=50.0) for k in "abc"]), {"101"})
    goal = table[table.level == "goal"].iloc[0]
    assert goal.arrow == "improving" and goal.measures == 3 and goal.of == 3
    assert goal.goal == 3


def test_a_measure_without_history_lowers_the_count_it_is_judged_on():
    frames = [history({2018: 20, 2024: 30}, key=k) for k in ("a", "b")]
    table = sp.build(pd.concat(frames), pd.concat([dim(k, 3, upper=50.0) for k in "abc"]), {"101"})
    goal = table[table.level == "goal"].iloc[0]
    assert (goal.measures, goal.of) == (2, 3)


def test_a_planted_fault_is_caught():
    table = sp.build(history({2018: 20, 2024: 30}), dim(upper=50.0), {"101"})
    sp.check(table, {"101"})
    bad = table.copy()
    bad.loc[bad.level == "indicator", "arrow"] = "on_track"
    with pytest.raises(Bad, match="arrow"):
        sp.check(bad, {"101"})
    bad = table.copy()
    bad.loc[bad.level == "indicator", "start_score"] = 140.0
    with pytest.raises(Bad, match="range"):
        sp.check(bad, {"101"})


GOLD = "data/gold/"


def test_every_shipped_arrow_follows_the_rule_from_its_own_scores():
    table = pd.read_csv(GOLD + "fact_sdg_progress.csv", dtype={"area_code": str})
    ind = table[table.level == "indicator"]
    assert len(ind) > 1000
    for r in ind.sample(200, random_state=1).itertuples():
        assert sp.rating(r.start_score, r.end_score, r.start_year, r.end_year) == r.arrow


def test_the_shipped_arrows_cover_only_measures_with_a_history():
    table = pd.read_csv(GOLD + "fact_sdg_progress.csv", dtype={"area_code": str})
    history_keys = set(pd.read_csv(GOLD + "fact_area_history.csv").indicator)
    assert set(table[table.level == "indicator"].key) <= history_keys
    used = pd.read_csv(GOLD + "dim_sdg_indicator.csv")
    assert set(table[table.level == "indicator"].key) <= set(used[used.status == "used"].key)


def test_end_scores_equal_the_scores_of_the_index_when_the_end_year_is_the_index_year():
    # life expectancy's last yearly point is the figure behind the index, so the two scales agree.
    prog = pd.read_csv(GOLD + "fact_sdg_progress.csv", dtype={"area_code": str})
    scores = pd.read_csv(GOLD + "fact_sdg_scores.csv", dtype={"area_code": str})
    a = prog[(prog.level == "indicator") & (prog.key == "life_expectancy")].set_index("area_code").end_score
    b = scores[(scores.level == "indicator") & (scores.key == "life_expectancy")].set_index("area_code").score
    both = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    assert len(both) > 90
    assert (both.a - both.b).abs().max() < 0.6


def test_the_limit_on_the_page_quotes_a_share_that_the_data_still_show():
    """The page says counting every year changes about one arrow in five, mostly by one step."""
    prog = pd.read_csv(GOLD + "fact_sdg_progress.csv", dtype={"area_code": str})
    hist = pd.read_csv(GOLD + "fact_area_history.csv", dtype={"area_code": str})
    dim = pd.read_csv(GOLD + "dim_sdg_indicator.csv")
    ind = prog[prog.level == "indicator"]
    other = sp.by_slope(hist, dim, prog)
    moved = ind.arrow.map(sp.LEVEL) != other.map(sp.LEVEL)
    assert 0.15 <= moved.mean() <= 0.27
    steps = (ind.arrow.map(sp.LEVEL) - other.map(sp.LEVEL)).abs()[moved]
    assert (steps == 1).mean() > 0.9


def test_the_page_describes_the_rule_the_code_uses():
    import sdg_view
    text = " ".join(sdg_view.PROGRESS)
    assert str(sp.TARGET_YEAR) in text and "at least half" in text and "two of them" in text
    assert sp.MIN_MEASURES == 2
    assert set(sdg_view.ARROWS) == set(sp.ORDER) == set(sp.SYMBOL)
    assert sorted(sp.SYMBOL.values()) == sorted(["↑", "↗", "→", "↓"])
