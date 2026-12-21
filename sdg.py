"""A partial SDG index for the 98 municipalities, built on figures that exist for all of them.

The method is the SDSN and Bertelsmann Stiftung index as the Sustainable Development Report 2025
(printed pp. 50-52) and the United States Sustainable Development Report 2021 (printed pp. 61-63) set
it out for countries and for the US states:

- every indicator is rescaled from 0 (worst) to 100 (best) between a lower and an upper bound, and
  values beyond a bound are censored to 0 or 100;
- the upper bound follows a decision tree: (1) an absolute SDG target, (2) universal access or zero
  deprivation, (3) a science-based target, (4) the average of the top five performers (here, of the
  98 municipalities); the lower bound is the 2.5th percentile of the distribution;
- a goal score is the arithmetic mean of its indicator scores, the index the mean of the goal scores
  with equal weights; nothing is imputed;
- an indicator must cover at least 80% of the units, and no indicator is repeated across goals.

Two rules are ours, not SDSN's, and the page says so: a goal is scored only with at least three
indicators (the owner's decision of 16 December 2026), and the index needs at least 80% of the scored
goals. A municipality's goal is scored on the indicators that exist for it, as long as it has at least three
of them (the same minimum as for the goal); below that the goal is missing for it. A measure that
Statistics Denmark withholds for a small island (life expectancy) therefore does not remove the goal.

Only 9 of the 17 goals have three indicators that exist for every municipality, so this is a
partial index, shown with the goals it leaves out. ``build`` is pure; ``check`` holds its output.
"""

import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from i18n import mark
from weather import Bad

MIN_INDICATORS = 3  # our rule: a goal with fewer indicators is not scored
TOLERANCE = 0.0015  # scores are rounded to 0.001, so a mean of rounded parts may differ by up to 0.001
SHARE = (4, 5)      # 80%: of the units for an indicator, of the scored goals
LOWER_PERCENTILE = 2.5
TOP = 5             # the average of this many best performers sets an upper bound by rule 4
GOALS = {
    1: mark("No poverty"), 2: mark("Zero hunger"), 3: mark("Good health and well-being"),
    4: mark("Quality education"), 5: mark("Gender equality"), 6: mark("Clean water and sanitation"),
    7: mark("Affordable and clean energy"), 8: mark("Decent work and economic growth"),
    9: mark("Industry, innovation and infrastructure"), 10: mark("Reduced inequalities"),
    11: mark("Sustainable cities and communities"), 12: mark("Responsible consumption and production"),
    13: mark("Climate action"), 14: mark("Life below water"), 15: mark("Life on land"),
    16: mark("Peace, justice and strong institutions"), 17: mark("Partnerships for the goals"),
}
RULES = {
    1: "an absolute target in the SDGs",
    2: "universal access or zero deprivation",
    3: "a science-based target",
    4: "the average of the five best municipalities",
}


class Bound(NamedTuple):
    """An upper bound that a source sets (rule 3), with where it is read."""

    value: float
    source: str
    page: str


class Candidate(NamedTuple):
    key: str      # the measure's key in fact_area_indicators
    goal: int
    better: str   # "higher" or "lower"
    fixed: Bound | None = None


WHO = "WHO global air quality guidelines 2021, Table 0.1 (annual guideline level)"
WHO_PAGE = "p. xvii"
# NO2 has no fixed bound: the WHO annual guideline (10 µg per m³) lies above every municipality's modelled value
# (2.98 to 8.35), so used as the best value it sat on the wrong side of the worst value (7.95) and scored 95 of
# 98 municipalities 0, Copenhagen best (corrected 21 December 2026). Rule 4 (the five best) sets the bound.
# The goal of each measure: the proposal's coverage table of 16 December 2026, with premature deaths
# (goal 3) and young people not working or studying (goal 8) added on 18 December 2026, when the owner
# asked for health and other missing measures to be added. The 2.5th percentile
# is taken at the worse end, so a measure where less is better has its lower bound at the 97.5th.
CANDIDATES = [
    Candidate("life_expectancy", 3, "higher"), Candidate("gp_distance", 3, "lower"),
    Candidate("road_injuries", 3, "lower"), Candidate("premature_deaths", 3, "lower"),
    Candidate("higher_education", 4, "higher"), Candidate("class_size", 4, "lower"),
    Candidate("nursery_ratio", 4, "lower"), Candidate("kindergarten_ratio", 4, "lower"),
    Candidate("school_distance", 4, "lower"),
    Candidate("solar_power", 7, "higher"), Candidate("wind_power", 7, "higher"),
    Candidate("oil_gas_heating", 7, "lower"), Candidate("heat_pumps", 7, "higher"),
    Candidate("unemployment", 8, "lower"), Candidate("income", 8, "higher"), Candidate("jobs", 8, "higher"),
    Candidate("neet", 8, "lower"),
    Candidate("nature", 11, "higher"), Candidate("pm25", 11, "lower", Bound(5, WHO, WHO_PAGE)),
    Candidate("electric_cars", 11, "higher"), Candidate("commute", 11, "lower"),
    Candidate("no2", 11, "lower"), Candidate("sealed_land", 11, "lower"),
    Candidate("green_per_resident", 11, "higher"),
    Candidate("forest", 15, "higher"), Candidate("natura", 15, "higher"),
    Candidate("preserved", 15, "higher"), Candidate("protected_nature", 15, "higher"),
    Candidate("intensive_farmland", 15, "lower"), Candidate("n_deposition", 15, "lower"),
    Candidate("crime", 16, "lower"), Candidate("burglary", 16, "lower"),
    Candidate("election_turnout", 16, "higher"),
    # Goals with fewer than three indicators: listed so that the page shows what the index leaves out.
    Candidate("relative_poverty", 1, "lower"), Candidate("broadband", 9, "higher"),
    Candidate("cash_benefit_share", 1, "lower"), Candidate("negative_wealth", 1, "lower"),
    Candidate("employment_rate", 8, "higher"),
    Candidate("gender_employment_gap", 5, "lower"), Candidate("gender_income_gap", 5, "lower"),
    Candidate("women_elected", 5, "higher"),
    Candidate("sea_flood", 13, "lower"), Candidate("bathing", 14, "higher"),
]
# Measured and shown, but not in the index, and why.
NOT_SCORED = {
    "pm10": "PM10 and PM2.5 measure the same pollution, so only PM2.5 counts",
    "car_density": "not in the goal list that was approved",
    "death_rate": "it counts the same deaths as deaths before 70, so only those count",
    "birth_rate": "more births is not better or worse for a goal, so it is shown but not scored",
    "median_wealth": "no goal has a target for the wealth of the middle resident, so it is shown but not scored",
    "children_support": "more support can mean more need or better reach, so it is shown but not scored",
    "immigrants": "the share of immigrants is not better or worse for a goal, so it is shown but not scored",
    "fertility": "more children per woman is not better or worse for a goal, so it is shown but not scored",
}


def needed(count: int, share: tuple[int, int] = SHARE) -> int:
    """The smallest whole number that is at least 80% of ``count``."""
    return math.ceil(count * share[0] / share[1])


def upper_bound(values: pd.Series, better: str, fixed: float | None = None) -> float:
    """The value that scores 100: a rule's, else the average of the five best values."""
    if fixed is not None:
        return float(fixed)
    ordered = values.dropna().sort_values(ascending=better == "lower")
    return float(ordered.iloc[:TOP].mean())


def lower_bound(values: pd.Series, better: str) -> float:
    """The value that scores 0: the 2.5th percentile at the worse end (linear between ranks)."""
    q = LOWER_PERCENTILE if better == "higher" else 100 - LOWER_PERCENTILE
    return float(np.percentile(values.dropna(), q))


def rescale(values: pd.Series, upper: float, lower: float) -> pd.Series:
    """0 at ``lower`` and 100 at ``upper`` (either may be the larger), censored beyond them."""
    if upper == lower:
        raise Bad("an indicator's two bounds are the same, so it cannot be scaled")
    return ((values - lower) / (upper - lower) * 100).clip(0, 100)


def _goal_of(candidates: list[Candidate]) -> dict[str, int]:
    keys = [c.key for c in candidates]
    again = sorted({k for k in keys if keys.count(k) > 1})
    if again:
        raise ValueError(f"{', '.join(again)} is used twice: an indicator may not repeat across goals")
    bad = sorted({c.goal for c in candidates if c.goal not in GOALS})
    if bad:
        raise ValueError(f"goal {bad[0]} is not one of the seventeen")
    return {c.key: c.goal for c in candidates}


def build(areas: pd.DataFrame, municipalities: set[str],
          candidates: list[Candidate] = CANDIDATES) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The indicator table (``dim_sdg_indicator``) and the scores (``fact_sdg_scores``).

    ``areas`` is fact_area_indicators: area_code, indicator, period, value.
    """
    _goal_of(candidates)
    towns = sorted(municipalities)
    wide = areas[areas.area_code.isin(towns)].pivot(index="area_code", columns="indicator", values="value")
    wide = wide.reindex(towns)
    wanted = needed(len(towns))

    rows = []
    for c in candidates:
        count = int(wide[c.key].notna().sum()) if c.key in wide else 0
        row = {"key": c.key, "goal": c.goal, "better": c.better, "status": "used", "reason": "",
               "n_values": count, "upper_bound": np.nan, "upper_rule": np.nan, "upper_source": "",
               "lower_bound": np.nan, "lower_rule": ""}
        if count < wanted:
            row |= {"status": "dropped",
                    "reason": f"{count} of {len(towns)} municipalities have a value; at least {wanted} are needed"}
        rows.append(row)
    for key, why in NOT_SCORED.items():
        count = int(wide[key].notna().sum()) if key in wide else 0
        rows.append({"key": key, "goal": np.nan, "better": "", "status": "not used", "reason": why,
                     "n_values": count, "upper_bound": np.nan, "upper_rule": np.nan, "upper_source": "",
                     "lower_bound": np.nan, "lower_rule": ""})
    dim = pd.DataFrame(rows)

    # A goal is scored only with at least three indicators that kept their place.
    kept = dim[dim.status == "used"].groupby("goal").key.count()
    for goal, count in kept.items():
        if count < MIN_INDICATORS:
            dim.loc[(dim.goal == goal) & (dim.status == "used"), ["status", "reason"]] = [
                "goal not scored", f"goal {int(goal)} has {count} indicators; at least {MIN_INDICATORS} are needed"]
    used = dim[dim.status == "used"]
    goals = sorted(set(used.goal.astype(int)))

    by_key = {c.key: c for c in candidates}
    scored = {}
    for position in used.index:
        key = dim.at[position, "key"]
        c = by_key[key]
        values = wide[key]
        upper = upper_bound(values, c.better, c.fixed.value if c.fixed else None)
        lower = lower_bound(values, c.better)
        if (upper > lower) != (c.better == "higher"):
            raise Bad(f"sdg: {key}: the best bound {upper} is on the wrong side of the worst bound {lower} "
                      f"for a measure where {c.better} is better")
        scored[key] = rescale(values, upper, lower)
        dim.loc[position, ["upper_bound", "upper_rule", "upper_source", "lower_bound", "lower_rule"]] = [
            upper, 3 if c.fixed else 4,
            f"{c.fixed.source}, {c.fixed.page}" if c.fixed else f"{RULES[4]} (SDSN rule 4)",
            lower, f"{LOWER_PERCENTILE}th percentile of the municipalities, at the worse end"]
    scores = pd.DataFrame(scored, index=towns)

    out = []
    for key, column in scores.items():
        found = column.dropna()
        out.append(pd.DataFrame({
            "area_code": found.index, "level": "indicator", "key": key, "goal": by_key[key].goal,
            "value": wide.loc[found.index, key].to_numpy(), "score": found.to_numpy()}))

    goal_scores, counts = {}, {}
    for goal in goals:
        members = dim[(dim.status == "used") & (dim.goal == goal)].key.tolist()
        have = scores[members].notna().sum(axis=1)
        mean = scores[members].mean(axis=1)
        ok = have >= MIN_INDICATORS
        goal_scores[goal] = mean.where(ok)
        counts[goal] = have.where(ok)
        found = mean[ok]
        out.append(pd.DataFrame({
            "area_code": found.index, "level": "goal", "key": str(goal), "goal": goal,
            "score": found.to_numpy(), "indicators": have[ok].to_numpy(),
            "coverage": (have[ok] / len(members)).to_numpy()}))

    if goals:
        table = pd.DataFrame(goal_scores)
        got = table.notna().sum(axis=1)
        ok = got >= needed(len(goals))
        indicators = pd.DataFrame(counts).sum(axis=1)
        out.append(pd.DataFrame({
            "area_code": table.index[ok], "level": "index", "key": "index",
            "score": table.mean(axis=1)[ok].to_numpy(), "indicators": indicators[ok].to_numpy(),
            "goals": got[ok].to_numpy(), "coverage": (got[ok] / len(goals)).to_numpy()}))

    columns = ["area_code", "level", "key", "goal", "value", "score", "indicators", "goals", "coverage"]
    fact = (pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=columns)).reindex(columns=columns)
    for column in ("goal", "indicators", "goals"):
        fact[column] = fact[column].astype("Int64")
    order = {"indicator": 0, "goal": 1, "index": 2}
    fact = fact.sort_values(["area_code", "level", "key"], key=lambda s: s.map(order) if s.name == "level" else s,
                            ignore_index=True)
    for column in ("goal", "n_values"):
        if column in dim:
            dim[column] = dim[column].astype("Int64")
    fact[["value", "score"]] = fact[["value", "score"]].round(3)
    fact["coverage"] = fact.coverage.astype(float).round(3)
    dim[["upper_bound", "lower_bound"]] = dim[["upper_bound", "lower_bound"]].astype(float).round(4)
    return dim, fact


def check(dim: pd.DataFrame, fact: pd.DataFrame, municipalities: set[str]) -> None:
    """Raise ``Bad`` unless the scores obey the rules they were made by."""
    wanted = needed(len(municipalities))
    used = dim[dim.status == "used"]
    wrong = used[(used.upper_bound > used.lower_bound) != (used.better == "higher")]
    if len(wrong):
        raise Bad(f"sdg: {wrong.key.iloc[0]} has its best bound on the wrong side of its worst bound")
    few = used[used["n_values"] < wanted]
    if len(few):
        raise Bad(f"sdg: {few.key.iloc[0]} has {few['n_values'].iloc[0]} values; at least {wanted} are needed")
    if not fact.score.between(0, 100).all():
        raise Bad("sdg: a score is outside the range 0 to 100")
    in_goal = used.groupby("goal").key.count()
    goal_rows = fact[fact.level == "goal"]
    thin = goal_rows[(goal_rows.indicators < MIN_INDICATORS)
                     | (goal_rows.goal.map(in_goal).fillna(0) < MIN_INDICATORS)]
    if len(thin):
        raise Bad(f"sdg: goal {thin.key.iloc[0]} is scored with fewer than three indicators")
    pieces = fact[fact.level == "indicator"].groupby(["area_code", "goal"]).score.agg(["mean", "count"])
    both = goal_rows.set_index(["area_code", "goal"]).join(pieces)
    if (both.indicators != both["count"]).any() or ((both.score - both["mean"]).abs() > TOLERANCE).any():
        raise Bad("sdg: a goal score is not the mean of its indicator scores")
    index = fact[fact.level == "index"].set_index("area_code")
    means = goal_rows.groupby("area_code").score.mean().reindex(index.index)
    if ((index.score - means).abs() > TOLERANCE).any():
        raise Bad("sdg: the index is not the mean of its goal scores")
    scored_goals = len(set(goal_rows.goal))
    if (index.goals < needed(scored_goals)).any() or (index.goals != goal_rows.groupby("area_code").size().reindex(index.index)).any():
        raise Bad("sdg: the index rests on too few goals, or on a count that is wrong")
