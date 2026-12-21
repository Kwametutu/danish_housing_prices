"""The SDG index: its rules, each with a fault planted to watch the check fail.

Rules (SDSN and Bertelsmann Stiftung, Sustainable Development Report 2025, printed pp. 50-52, and the
US Sustainable Development Report 2021, printed pp. 61-63; the two rules marked "ours" are not SDSN's):
min-max scaling censored at 0 and 100; upper bound by the decision tree, lower bound the 2.5th
percentile; goal score the arithmetic mean of its indicators; index the mean of the goals, equal
weights; no imputation; an indicator needs at least 80% of the units; a goal needs at least three
indicators (ours); a municipality scores a goal on the indicators it has, from three up.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import sdg
from weather import Bad

TOWNS = [str(100 + n) for n in range(98)]


def long(**columns) -> pd.DataFrame:
    """Figures by indicator: ``name=[98 values]`` (None for a gap), municipalities in order."""
    rows = [(code, key, "2024", value) for key, values in columns.items()
            for code, value in zip(TOWNS, values) if value is not None]
    return pd.DataFrame(rows, columns=["area_code", "indicator", "period", "value"])


def ramp(start=1.0, step=1.0):
    return [start + step * n for n in range(98)]


def candidates(*rows):
    return [sdg.Candidate(*row) for row in rows]


def test_a_value_count_needs_four_fifths_of_the_units():
    assert sdg.needed(98) == 79 and sdg.needed(3) == 3 and sdg.needed(4) == 4
    assert sdg.needed(5) == 4 and sdg.needed(6) == 5 and sdg.needed(7) == 6


def test_the_upper_bound_is_the_average_of_the_five_best_unless_a_rule_gives_one():
    values = pd.Series(ramp())  # 1 .. 98
    assert sdg.upper_bound(values, "higher") == pytest.approx(np.mean([94, 95, 96, 97, 98]))
    assert sdg.upper_bound(values, "lower") == pytest.approx(3.0)  # the mean of 1 to 5
    assert sdg.upper_bound(values, "lower", fixed=0.5) == 0.5


def test_the_lower_bound_is_the_2_5th_percentile_at_the_worse_end():
    values = pd.Series(ramp())
    assert sdg.lower_bound(values, "higher") == pytest.approx(np.percentile(values, 2.5))
    assert sdg.lower_bound(values, "lower") == pytest.approx(np.percentile(values, 97.5))


def test_scores_run_from_0_to_100_and_are_censored_at_the_ends():
    values = pd.Series([0.0, 5.0, 10.0, 15.0, 20.0])
    up = sdg.rescale(values, upper=15.0, lower=5.0)
    assert up.tolist() == [0.0, 0.0, 50.0, 100.0, 100.0]
    down = sdg.rescale(values, upper=5.0, lower=15.0)  # lower is better
    assert down.tolist() == [100.0, 100.0, 50.0, 0.0, 0.0]


def test_equal_bounds_cannot_be_scaled():
    with pytest.raises(Bad):
        sdg.rescale(pd.Series([1.0, 2.0]), upper=3.0, lower=3.0)


def test_an_indicator_with_fewer_than_79_municipal_values_is_dropped_with_its_reason():
    short = ramp()
    short[:20] = [None] * 20  # 78 values
    enough = ramp()
    enough[:19] = [None] * 19  # 79 values
    rows = candidates(("short", 3, "higher"), ("enough", 3, "higher"))
    dim, _ = sdg.build(long(short=short, enough=enough), set(TOWNS), rows)
    short_row = dim[dim.key == "short"].iloc[0]
    assert short_row.status == "dropped" and "78" in short_row.reason and "79" in short_row.reason
    assert dim[dim.key == "enough"].iloc[0].status != "dropped"
    assert dim[dim.key == "enough"].iloc[0].n_values == 79


def three_goal_figures():
    return long(a=ramp(), b=ramp(2, 2), c=ramp(3, 0.5))


THREE = candidates(("a", 3, "higher"), ("b", 3, "lower"), ("c", 3, "higher"))


def test_a_goal_score_is_the_arithmetic_mean_of_its_indicator_scores():
    dim, fact = sdg.build(three_goal_figures(), set(TOWNS), THREE)
    me = fact[fact.area_code == TOWNS[40]]
    scores = me[me.level == "indicator"].set_index("key").score
    goal = me[(me.level == "goal") & (me.key == "3")].score.iloc[0]
    assert goal == pytest.approx(scores.mean())
    assert len(scores) == 3


def test_every_score_and_bound_is_in_range():
    dim, fact = sdg.build(three_goal_figures(), set(TOWNS), THREE)
    assert fact.score.between(0, 100).all()
    top = dim[dim.status == "used"]
    assert (top.upper_bound != top.lower_bound).all()


def test_a_goal_with_two_indicators_is_not_scored():
    rows = candidates(("a", 3, "higher"), ("b", 3, "lower"))
    dim, fact = sdg.build(long(a=ramp(), b=ramp()), set(TOWNS), rows)
    assert not (fact.level == "goal").any() and not (fact.level == "index").any()
    assert set(dim[dim.key.isin(["a", "b"])].status) == {"goal not scored"}
    assert "3" in dim.reason.iloc[0] or "three" in dim.reason.iloc[0]


def five_indicator_figures(gaps):
    """Five indicators in one goal; ``gaps`` says how many a municipality lacks (municipality 0)."""
    frame = long(a=ramp(), b=ramp(), c=ramp(), d=ramp(), e=ramp())
    drop = ["a", "b", "c", "d", "e"][:gaps]
    return frame[~((frame.area_code == TOWNS[0]) & frame.indicator.isin(drop))]


FIVE = candidates(*[(k, 3, "higher") for k in "abcde"])


@pytest.mark.parametrize("missing, scored", [(0, True), (1, True), (2, True), (3, False)])
def test_a_municipality_scores_a_goal_on_the_indicators_it_has_from_three_up(missing, scored):
    _, fact = sdg.build(five_indicator_figures(missing), set(TOWNS), FIVE)
    mine = fact[(fact.area_code == TOWNS[0]) & (fact.level == "goal")]
    assert len(mine) == int(scored)
    if scored:
        assert mine.indicators.iloc[0] == 5 - missing


def test_nothing_is_filled_in_for_a_missing_figure():
    _, fact = sdg.build(five_indicator_figures(1), set(TOWNS), FIVE)
    mine = fact[(fact.area_code == TOWNS[0]) & (fact.level == "indicator")]
    assert set(mine.key) == {"b", "c", "d", "e"}
    assert mine.score.notna().all()


def two_goals():
    figures = long(**{k: ramp() for k in "abcdef"})
    return figures, candidates(*[(k, 3, "higher") for k in "abc"], *[(k, 4, "higher") for k in "def"])


def test_the_index_is_the_mean_of_the_goal_scores_with_equal_weights():
    figures, rows = two_goals()
    _, fact = sdg.build(figures, set(TOWNS), rows)
    me = fact[fact.area_code == TOWNS[10]]
    goals = me[me.level == "goal"].score
    index = me[me.level == "index"].iloc[0]
    assert index.score == pytest.approx(goals.mean())
    assert index.goals == 2 and index.indicators == 6 and index.coverage == 1.0


def test_the_index_needs_four_fifths_of_the_scored_goals():
    figures, rows = two_goals()
    gone = figures[~((figures.area_code == TOWNS[0]) & figures.indicator.isin(list("def")))]
    _, fact = sdg.build(gone, set(TOWNS), rows)
    mine = fact[(fact.area_code == TOWNS[0]) & (fact.level == "goal")]
    assert mine.key.tolist() == ["3"]  # goal 4 is missing
    assert not ((fact.area_code == TOWNS[0]) & (fact.level == "index")).any()  # 1 of 2 goals


def test_no_indicator_is_used_in_two_goals():
    with pytest.raises(ValueError, match="twice"):
        sdg.build(long(a=ramp()), set(TOWNS), candidates(("a", 3, "higher"), ("a", 4, "higher")))
    keys = [c.key for c in sdg.CANDIDATES]
    assert len(keys) == len(set(keys))


def test_the_real_candidates_are_scored_in_nine_goals_and_name_their_sources():
    scored = {}
    for c in sdg.CANDIDATES:
        scored.setdefault(c.goal, []).append(c.key)
    assert sorted(g for g, keys in scored.items() if len(keys) >= sdg.MIN_INDICATORS) == [1, 3, 4, 5, 7, 8, 11, 15, 16]
    for c in sdg.CANDIDATES:
        if c.fixed is not None:
            assert c.fixed.source and c.fixed.page, c.key  # a science-based bound is cited with its page


def test_a_goal_not_in_the_list_of_seventeen_is_refused():
    with pytest.raises(ValueError, match="goal"):
        sdg.build(long(a=ramp()), set(TOWNS), candidates(("a", 18, "higher")))


# Planted faults: each check must fail on a table that breaks the rule it holds.
def built():
    figures, rows = two_goals()
    return sdg.build(figures, set(TOWNS), rows)


def test_the_check_passes_on_a_good_table():
    dim, fact = built()
    sdg.check(dim, fact, set(TOWNS))


def test_the_check_fails_on_a_score_out_of_range():
    dim, fact = built()
    fact.loc[fact.index[0], "score"] = 120.0
    with pytest.raises(Bad, match="range"):
        sdg.check(dim, fact, set(TOWNS))


def test_the_check_fails_on_a_goal_with_two_indicators():
    dim, fact = built()
    goal = (fact.area_code == TOWNS[0]) & (fact.level == "goal") & (fact.key == "3")
    fact.loc[goal, "indicators"] = 2
    with pytest.raises(Bad, match="three"):
        sdg.check(dim, fact, set(TOWNS))


def test_the_check_fails_on_an_indicator_with_too_few_values():
    dim, fact = built()
    dim.loc[dim.key == "a", "n_values"] = 70
    with pytest.raises(Bad, match="79"):
        sdg.check(dim, fact, set(TOWNS))


def test_the_check_fails_on_a_goal_mean_that_is_not_the_mean():
    dim, fact = built()
    goal = (fact.area_code == TOWNS[50]) & (fact.level == "goal") & (fact.key == "3")
    fact.loc[goal, "score"] = fact.loc[goal, "score"] + 7
    with pytest.raises(Bad, match="mean"):
        sdg.check(dim, fact, set(TOWNS))


def test_the_check_fails_when_the_index_is_not_the_mean_of_the_goals():
    dim, fact = built()
    index = (fact.area_code == TOWNS[50]) & (fact.level == "index")
    fact.loc[index, "score"] = fact.loc[index, "score"] - 3
    with pytest.raises(Bad, match="index"):
        sdg.check(dim, fact, set(TOWNS))


def test_the_published_scores_pass_their_own_check_and_rest_on_enough_goals():
    from pathlib import Path
    gold = Path(__file__).resolve().parent.parent / "data" / "gold"
    dim = pd.read_csv(gold / "dim_sdg_indicator.csv")
    fact = pd.read_csv(gold / "fact_sdg_scores.csv", dtype={"area_code": str})
    towns = pd.read_csv(gold / "dim_municipality.csv", dtype=str)
    municipalities = set(towns.area_code[towns.level == "municipality"])
    assert set(fact.area_code) <= municipalities
    sdg.check(dim, fact, municipalities)
    used = dim[dim.status == "used"]
    assert (used.groupby("goal").key.count() >= sdg.MIN_INDICATORS).all()
    assert fact[fact.level == "index"].goals.min() >= 3


# Corrections of 21 December 2026: the NO2 bounds were in the wrong order, and four islands lost goal 3.
GOLD = Path(__file__).resolve().parent.parent / "data" / "gold"


def test_a_measure_whose_bounds_are_in_the_wrong_order_is_refused():
    # the old NO2 rule: best 10 above worst 7.95 for a measure where lower is better
    values = [3 + 5 * n / 97 for n in range(98)]
    wrong = [sdg.Candidate("a", 3, "lower", sdg.Bound(10, "WHO", "p. 1")),
             sdg.Candidate("b", 3, "higher"), sdg.Candidate("c", 3, "higher")]
    with pytest.raises(Bad, match="wrong side"):
        sdg.build(long(a=values, b=ramp(), c=ramp()), set(TOWNS), wrong)


def test_the_check_fails_on_a_table_whose_bounds_are_in_the_wrong_order():
    dim, fact = built()
    dim.loc[dim.key == "a", ["upper_bound", "lower_bound"]] = [1.0, 90.0]  # higher is better, best below worst
    with pytest.raises(Bad, match="wrong side"):
        sdg.check(dim, fact, set(TOWNS))


def test_in_the_shipped_scores_the_best_bound_is_on_the_better_side_and_the_dirtiest_air_scores_lowest():
    dim = pd.read_csv(GOLD / "dim_sdg_indicator.csv")
    used = dim[dim.status == "used"]
    lower = used[used.better == "lower"]
    higher = used[used.better == "higher"]
    assert len(lower) and (lower.upper_bound < lower.lower_bound).all()
    assert (higher.upper_bound > higher.lower_bound).all()
    fact = pd.read_csv(GOLD / "fact_sdg_scores.csv", dtype={"area_code": str})
    no2 = fact[(fact.level == "indicator") & (fact.key == "no2")]
    assert len(no2) == 98
    assert no2.loc[no2.value.idxmax(), "score"] == no2.score.min()
    assert no2.loc[no2.value.idxmin(), "score"] == no2.score.max()
    assert (no2.score > 0).sum() > 49  # the old bounds scored 3 of 98 above 0


def test_an_island_with_a_withheld_measure_keeps_the_goal_on_the_measures_it_has():
    figures = five_indicator_figures(1)  # municipality 0 lacks one of five
    _, fact = sdg.build(figures, set(TOWNS), FIVE)
    mine = fact[(fact.area_code == TOWNS[0]) & (fact.level == "goal")]
    assert mine.key.tolist() == ["3"] and mine.indicators.iloc[0] == 4
    two = five_indicator_figures(4)  # only one measure left: below the minimum of three
    _, fact = sdg.build(two, set(TOWNS), FIVE)
    assert not ((fact.area_code == TOWNS[0]) & (fact.level == "goal")).any()


def test_in_the_shipped_scores_every_index_rests_on_the_same_goals_and_the_islands_keep_goal_3():
    fact = pd.read_csv(GOLD / "fact_sdg_scores.csv", dtype={"area_code": str})
    dim = pd.read_csv(GOLD / "dim_sdg_indicator.csv")
    towns = pd.read_csv(GOLD / "dim_municipality.csv", dtype=str)
    towns = set(towns.area_code[towns.level == "municipality"])
    used = dim[dim.status == "used"]
    goals = set(used.goal.astype(int))
    rows = fact[fact.level == "goal"]
    per = rows.groupby("area_code").goal.apply(set)
    short = {a: goals - g for a, g in per.items() if goals - g}
    # a goal may be missing for a municipality only when it has fewer than the minimum of measures
    for area, missing in short.items():
        for goal in missing:
            have = ((fact.area_code == area) & (fact.level == "indicator") & (fact.goal == goal)).sum()
            assert have < sdg.MIN_INDICATORS, (area, goal)
    assert set(per.index) == towns
    index = fact[fact.level == "index"]
    assert (index.goals == len(goals)).all()
    # life expectancy is withheld for Samsø, Læsø, Ærø and Fanø; goal 3 stays on their other measures
    for island in ("741", "825", "492", "563"):
        mine = fact[(fact.area_code == island) & (fact.level == "indicator") & (fact.goal == 3)]
        assert "life_expectancy" not in set(mine.key) and len(mine) == 3
        assert 3 in set(per[island])
