"""Progress towards the goals for each municipality: the four-arrow rule of the SDG Index.

The rule is the Sustainable Development Report 2024 (annex, "SDG Trends", printed pp. 74-75). For a
measure, the score (0 to 100, on the same scale as the index) in its first year is compared with the
score in its last year:

- the *observed* rate is the average yearly gain between the two;
- the *required* rate is the yearly gain that would reach the best level (a score of 100) by 2030;
- on track: the observed rate is at least the required one, or the score is already 100;
- moderately improving: at least half of the required rate;
- stagnating: a gain below half of the required rate, or none;
- decreasing: the score fell.

Three departures from the report, put to and accepted by the owner on 18 December 2026: the first year
is the first year of our yearly history (2016, or 2018 for a measure pooled over three years), not 2015;
the best level is the one the index uses (the average of the five best municipalities, or a WHO limit),
not the report's green threshold; and every year is scored on the bounds of the newest figures, so a
change of score is a change of the figure itself. Two more are ours: a measure needs at least four
years between its first and last point, and a goal gets an arrow, from the rounded mean of its
measures' arrows, only with at least two measures that have one. The report does not say how it
averages arrows for a goal.

``build`` is pure; ``check`` holds its output.
"""

import numpy as np
import pandas as pd

from sdg import rescale
from weather import Bad

TARGET_YEAR = 2030
BEST = 100.0
MIN_SPAN = 4        # years between the first and the last point of a measure
MIN_MEASURES = 2    # measures with an arrow that a goal needs for its own
ORDER = ["decreasing", "stagnating", "improving", "on_track"]
LEVEL = {arrow: position for position, arrow in enumerate(ORDER)}
SYMBOL = {"on_track": "↑", "improving": "↗", "stagnating": "→", "decreasing": "↓"}
COLUMNS = ["area_code", "level", "key", "goal", "start_year", "end_year", "start_score", "end_score",
           "arrow", "measures", "of"]


def required(start: float, first_year: int) -> float:
    """The yearly gain in score that reaches the best level by 2030."""
    return (BEST - start) / (TARGET_YEAR - first_year)


def rating(start: float, end: float, first_year: int, last_year: int) -> str | None:
    """The arrow for a measure, or ``None`` without both points or with fewer than four years between them."""
    if pd.isna(start) or pd.isna(end) or last_year - first_year < MIN_SPAN:
        return None
    if end >= BEST:
        return "on_track"
    if end < start:
        return "decreasing"
    observed = (end - start) / (last_year - first_year)
    needed = required(start, first_year)
    if observed >= needed:
        return "on_track"
    return "improving" if observed >= needed / 2 else "stagnating"


def goal_rating(ratings: list[str | None]) -> str | None:
    """The mean of the measures' arrows (0 to 3), rounded half up; ``None`` with fewer than two."""
    found = [LEVEL[r] for r in ratings if r is not None]
    if len(found) < MIN_MEASURES:
        return None
    return ORDER[int(np.floor(sum(found) / len(found) + 0.5))]


def build(history: pd.DataFrame, dim: pd.DataFrame, municipalities: set[str]) -> pd.DataFrame:
    """``fact_sdg_progress``: one row per municipality and measure with an arrow, then one per goal.

    ``history`` is fact_area_history (area_code, indicator, year, value); ``dim`` is dim_sdg_indicator.
    """
    used = dim[dim.status == "used"]
    rows = []
    for _, spec in used.iterrows():
        series = history[(history.indicator == spec.key) & history.area_code.isin(municipalities)]
        if series.empty:
            continue
        first, last = int(series.year.min()), int(series.year.max())
        wide = series.pivot(index="area_code", columns="year", values="value")
        if first not in wide or last not in wide:
            continue
        start = rescale(wide[first], spec.upper_bound, spec.lower_bound)
        end = rescale(wide[last], spec.upper_bound, spec.lower_bound)
        for code in wide.index:
            arrow = rating(start[code], end[code], first, last)
            if arrow is not None:
                rows.append({"area_code": code, "level": "indicator", "key": spec.key, "goal": int(spec.goal),
                             "start_year": first, "end_year": last, "start_score": start[code],
                             "end_score": end[code], "arrow": arrow})
    columns = [c for c in COLUMNS if c not in ("measures", "of")]
    indicators = pd.DataFrame(rows, columns=columns)
    in_goal = used.groupby("goal").key.count()
    goals = []
    for (code, goal), part in indicators.groupby(["area_code", "goal"]):
        arrow = goal_rating(part.arrow.tolist())
        if arrow is not None:
            goals.append({"area_code": code, "level": "goal", "key": str(goal), "goal": goal,
                          "arrow": arrow, "measures": len(part), "of": int(in_goal[goal])})
    out = pd.concat([indicators, pd.DataFrame(goals)], ignore_index=True).reindex(columns=COLUMNS)
    for column in ("goal", "start_year", "end_year", "measures", "of"):
        out[column] = out[column].astype("Int64")
    out[["start_score", "end_score"]] = out[["start_score", "end_score"]].astype(float).round(3)
    order = {"indicator": 0, "goal": 1}
    return out.sort_values(["area_code", "level", "key"], ignore_index=True,
                           key=lambda s: s.map(order) if s.name == "level" else s)


def check(table: pd.DataFrame, municipalities: set[str]) -> None:
    """Raise ``Bad`` unless every arrow follows from the scores beside it."""
    if not set(table.area_code) <= municipalities:
        raise Bad("sdg progress: an arrow is given to an area that is not a municipality")
    ind = table[table.level == "indicator"]
    scores = ind[["start_score", "end_score"]]
    if not scores.stack().between(0, 100).all():
        raise Bad("sdg progress: a score is outside the range 0 to 100")
    expected = [rating(r.start_score, r.end_score, r.start_year, r.end_year) for r in ind.itertuples()]
    if list(ind.arrow) != expected:
        raise Bad("sdg progress: an arrow does not follow from its start and end scores")
    goals = table[table.level == "goal"]
    mine = ind.groupby(["area_code", "goal"]).arrow.apply(list)
    for r in goals.itertuples():
        arrows = mine[(r.area_code, r.goal)]
        if goal_rating(arrows) != r.arrow or len(arrows) != r.measures:
            raise Bad(f"sdg progress: goal {r.key} of {r.area_code} does not follow from its measures")


def by_slope(history: pd.DataFrame, dim: pd.DataFrame, table: pd.DataFrame) -> pd.Series:
    """The arrows again, with the least-squares gain over every year in place of the first and last point.

    Used only to say how much the first-and-last rule matters (the page quotes it); ``table`` is ``build``'s output.
    """
    specs = dim.set_index("key")
    ind = table[table.level == "indicator"]
    by_pair = {k: g.sort_values("year") for k, g in history.groupby(["area_code", "indicator"])}
    out = []
    for r in ind.itertuples():
        spec = specs.loc[r.key]
        x = by_pair[(r.area_code, r.key)]
        scores = rescale(x.value, spec.upper_bound, spec.lower_bound).to_numpy()
        slope = np.polyfit(x.year.to_numpy(), scores, 1)[0]
        needed = required(r.start_score, r.start_year)
        if r.end_score >= BEST:
            arrow = "on_track"
        elif slope < 0:
            arrow = "decreasing"
        else:
            arrow = "on_track" if slope >= needed else "improving" if slope >= needed / 2 else "stagnating"
        out.append(arrow)
    return pd.Series(out, index=ind.index)
