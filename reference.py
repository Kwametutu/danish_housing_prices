"""Hold a rebuilt reference table against the one already published.

The distance and climate-outlook tables are not fetched by the refresh. A person rebuilds them
about once a year, and ``pipeline.py`` copies them into ``data/gold``. A rebuilt table that is
smaller, older, missing places or on another scale is a faulty build, not a new release, so it
is held against the published table before it replaces it, as the fetched tables are.

Two tiers of bound. A table inside the ordinary bound is published as it is: the distances
rebuild of December 2026 moved the typical day-care distance of a postcode to 0.81 times the
earlier figure, which is inside. A table outside it needs ``--accept-reference-rebuild``, for a
rebuild that is meant. A table outside the impossible bound (a typical figure ten times as large,
or a table under 60% of the published rows) is never accepted: its unit or its source is wrong,
and the reference file is to be repaired.
"""

from dataclasses import dataclass

import pandas as pd

import checks

MIN_ROWS = 0.6  # a table with fewer of the published rows than this is broken, whatever the reason


@dataclass(frozen=True)
class Hold:
    """What to compare for one reference table."""

    name: str
    key: tuple[str, ...]     # one row per key
    places: tuple[str, ...]  # columns whose values may not vanish (a postcode, a municipality)
    version: str             # column with the release or build date, ordered as text
    group: tuple[str, ...]   # the typical figure is compared within each of these groups
    value: str               # the figure whose typical size is compared
    ordinary: tuple[float, float]   # new typical / published typical inside this: no key needed
    impossible: tuple[float, float]  # outside this: refused, whatever a person accepts
    extra: tuple[str, ...] = ()      # more figures whose typical size is held to the impossible bound


DISTANCES = Hold("fact_postcode_distances.csv", ("postcode", "kind"), ("postcode", "area_code"),
                 "map_date", ("kind",), "median_m", (0.65, 1.5), (0.4, 2.5),
                 ("mean_m", "p10_m", "p90_m", "within_1km"))
OUTLOOK = Hold("fact_climate_outlook.csv", ("area_code", "measure", "scenario", "period"),
               ("area_code",), "version", ("measure", "scenario", "period"), "value",
               (0.7, 1.4), (0.25, 4.0), ("value_low", "value_high"))
BLANK = 0.05  # a column may not become this much emptier (share of rows) than the published one


def hold(spec: Hold, held: pd.DataFrame, new: pd.DataFrame, rebuilt: bool = False,
         older: bool = False) -> str:
    """Raise ``checks.Refused`` unless ``new`` may replace ``held``; return a line for the log.

    ``rebuilt`` is ``--accept-reference-rebuild`` (a smaller table, a vanished place, a typical
    figure outside the ordinary bound) and ``older`` is ``--accept-older-release``.
    """
    name = spec.name
    if spec.version in new and new[spec.version].isna().any():
        raise checks.Refused(f"{name} has rows with no {spec.version}: the build is broken, repair it")
    if new.duplicated(list(spec.key)).any():
        raise checks.Refused(f"{name} holds {int(new.duplicated(list(spec.key)).sum()):,} rows twice: "
                             "the build is broken, repair it")
    lost = sorted(set(held.columns) - set(new.columns))
    if lost:
        raise checks.Refused(f"{name} has lost the column {', '.join(lost)}: the build is broken, repair it")
    for column in held.columns:
        before, after = held[column].isna().mean(), new[column].isna().mean()
        if after - before > BLANK:
            raise checks.Refused(f"{name}: {column} is blank in {after:.0%} of the rows, was {before:.0%}: "
                                 "the build is broken, repair it")
    if len(new) < MIN_ROWS * len(held):
        raise checks.Refused(f"{name} has {len(new):,} rows, under {MIN_ROWS:.0%} of the "
                             f"{len(held):,} published: the build is broken, repair it")
    if len(new) < len(held) and not rebuilt:
        raise checks.Refused(f"{name} has {len(new):,} rows, fewer than the {len(held):,} "
                             "published. If that is meant, run again with --accept-reference-rebuild")
    # A table published before it carried a version column has no version to be older than.
    if spec.version in held and new[spec.version].max() < held[spec.version].max() and not older:
        raise checks.Refused(
            f"{name} is from {new[spec.version].max()}, older than the published "
            f"{held[spec.version].max()}. If that is meant, run again with --accept-older-release")
    for column in spec.places:
        gone = sorted(set(held[column]) - set(new[column]))
        if gone and not rebuilt:
            raise checks.Refused(
                f"{name}: {len(gone)} published {column} values vanished, e.g. {gone[0]}. If that "
                "is meant, run again with --accept-reference-rebuild")
    lost = held[list(spec.key)].merge(new[list(spec.key)], how="left", indicator=True)
    lost = int((lost._merge == "left_only").sum())
    if lost and not rebuilt:
        raise checks.Refused(f"{name}: {lost:,} published rows vanished. If that is meant, "
                             "run again with --accept-reference-rebuild")
    old = held.groupby(list(spec.group))[spec.value].median()
    now = new.groupby(list(spec.group))[spec.value].median()
    # A group that had figures and has none now would drop out of the ratio and pass unseen.
    empty = old[old.notna() & now.reindex(old.index).isna()]
    if len(empty):
        raise checks.Refused(f"{name}: {spec.value} is blank in every row of {len(empty)} group(s), e.g. "
                             f"{', '.join(map(str, empty.index[0] if isinstance(empty.index[0], tuple) else (empty.index[0],)))}: "
                             "the build is broken, repair it")
    for column in spec.extra:
        before = held.groupby(list(spec.group))[column].median()
        after = new.groupby(list(spec.group))[column].median()
        factor = (after / before.where(before > 0)).dropna()
        if len(before.dropna()) and (len(factor) < len(before.dropna()) * 0.5 or
                                     ((factor < spec.impossible[0]) | (factor > spec.impossible[1])).any()):
            raise checks.Refused(f"{name}: the typical {column} is zero, blank or on another scale than the "
                                 "published figure (a wrong unit or source): the build is broken, repair it")
    ratio = (now / old.where(old > 0)).dropna()
    worst = (ratio - 1).abs().idxmax() if len(ratio) else None
    label = lambda group: ", ".join(map(str, group if isinstance(group, tuple) else (group,)))
    for group, factor in ratio.items():
        if not spec.impossible[0] <= factor <= spec.impossible[1]:
            raise checks.Refused(
                f"{name}: the typical {spec.value} for {label(group)} is {factor:.2f} times the "
                "published figure, a wrong unit or source. Repair the reference file; no key "
                "accepts this")
    for group, factor in ratio.items():
        if not spec.ordinary[0] <= factor <= spec.ordinary[1] and not rebuilt:
            raise checks.Refused(
                f"{name}: the typical {spec.value} for {label(group)} is {factor:.2f} times the "
                f"published figure (ordinary {spec.ordinary[0]} to {spec.ordinary[1]}). If the "
                "rebuild is meant, run again with --accept-reference-rebuild")
    shown = f"typical {spec.value} up to {ratio[worst]:.2f} times the published" if worst is not None else "no group to compare"
    return f"{name}: {len(new):,} rows from {new[spec.version].max()}, {shown}"
