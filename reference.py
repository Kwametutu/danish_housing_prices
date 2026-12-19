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

import datetime as dt
import re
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


@dataclass(frozen=True)
class Figures:
    """What to hold for a table that is built by hand or by a map job and carries no release column.

    Two tiers, as for ``Hold``: a reason in ``broken`` is never accepted (a table on another scale, a
    column that went blank, a period in the future, a column that lost a fifth of its places); a reason
    in ``needs`` waits for a person (a typical figure outside the ordinary bound, one place fewer).
    """

    name: str                      # the path under the repository, as the build files are named
    key: tuple[str, ...]           # one row per key
    values: tuple[str, ...]        # the numeric columns
    group: str | None = None       # the typical figure is compared within each value of this column
    period: str | None = None      # column holding a year such as "2026" or "draft 2026"
    percent_groups: tuple[str, ...] = ()   # groups whose figure is a share of an area, at most 100
    percent_columns: tuple[str, ...] = ()  # value columns that are shares of an area, at most 100
    ordinary: tuple[float, float] = (0.85, 1.2)   # new typical / published typical inside this: no person needed
    impossible: tuple[float, float] = (0.7, 1.4)  # outside this: refused, whatever a person accepts
    kept: float = 0.8              # share of the published non-zero figures that must stay non-zero


ENVIRONMENT = Figures("data/reference/environment.csv", ("area_code", "indicator"), ("value",), "indicator",
                      "period", percent_groups=("natura", "preserved", "sea_flood", "protected_nature"))
GREEN = Figures("data/reference/green_shares.csv", ("area_code",), ("forest", "heath", "lake", "beach_km"),
                percent_columns=("forest", "heath", "lake"), ordinary=(0.85, 1.2), impossible=(0.5, 2.0))
# Net totals by sector: forests and land take up, so that sector's figures are mostly below zero.
CLIMATE_TRACE = Figures("data/reference/climate_trace.csv", ("area_code", "year", "sector"), ("tonnes",),
                        "sector", "year")
# KL's totals are net as well, so a municipality with much forest can be below zero.
KL_ACCOUNTS = Figures("data/reference/klimaregnskabet.csv", ("area_code", "year"), ("tonnes",),
                      "sector", "year")
FIGURES = {spec.name: spec for spec in (ENVIRONMENT, GREEN, CLIMATE_TRACE, KL_ACCOUNTS)}


def _years(text: pd.Series) -> list[int]:
    return [int(y) for t in text.dropna() for y in re.findall(r"\b(\d{4})\b", str(t))]


def figures(spec: Figures, old: pd.DataFrame, new: pd.DataFrame, today: dt.date) -> tuple[list[str], list[str]]:
    """Hold ``new`` against ``old``; return ``(broken, needs)``, the reasons never accepted and those a person may."""
    broken, needs = [], []
    name = spec.name.rsplit("/", 1)[-1]
    lost = sorted(set(old.columns) - set(new.columns))
    if lost:
        return [f"{name} has lost the column {', '.join(lost)}"], needs
    if new.duplicated(list(spec.key)).any():
        broken.append(f"{name} holds {int(new.duplicated(list(spec.key)).sum()):,} rows twice")
    numbers = {}
    for column in spec.values:
        was, now = pd.to_numeric(old[column], errors="coerce"), pd.to_numeric(new[column], errors="coerce")
        typed = new[column].notna() & new[column].astype(str).str.strip().ne("")
        if (now.isna() & typed).any():
            broken.append(f"{name}: {column} holds text where a number belongs, e.g. "
                          f"{new[column][now.isna() & typed].iloc[0]}")
        if now.isna().mean() - was.isna().mean() > BLANK:
            broken.append(f"{name}: {column} is blank in {now.isna().mean():.0%} of the rows, was {was.isna().mean():.0%}")
        numbers[column] = (was, now)
    if broken:
        return broken, needs
    groups = [None] if spec.group is None else sorted(set(old[spec.group]))
    if spec.group is not None:
        for group in groups:
            if group not in set(new[spec.group]):
                broken.append(f"{name} has no rows for {group}, which the published table has")
    for group in groups:
        in_old = slice(None) if group is None else (old[spec.group] == group)
        in_new = slice(None) if group is None else (new[spec.group] == group)
        label = "" if group is None else f" for {group}"
        if group is not None and not (new[spec.group] == group).any():
            continue
        for column, (was, now) in numbers.items():
            was, now = was[in_old], now[in_new]
            if column in spec.percent_columns or group in spec.percent_groups:
                if (now > 100).any():
                    broken.append(f"{name}: {column}{label} holds {now.max():g}, more than 100% of an area")
            before, after = int((was > 0).sum()), int((now > 0).sum())
            if before and after < spec.kept * before:
                broken.append(f"{name}: {column}{label} has a figure above zero for {after} places, "
                              f"was {before}: a shape or a tile is missing")
            elif before and after < before:
                needs.append(f"{name}: {column}{label} has a figure above zero for {after} places, was {before}")
            if before and after:
                factor = now[now > 0].median() / was[was > 0].median()
                if not spec.impossible[0] <= factor <= spec.impossible[1]:
                    broken.append(f"{name}: the typical {column}{label} is {factor:.2f} times the published "
                                  "figure, a wrong unit or source")
                elif not spec.ordinary[0] <= factor <= spec.ordinary[1]:
                    needs.append(f"{name}: the typical {column}{label} is {factor:.2f} times the published figure "
                                 f"(ordinary {spec.ordinary[0]} to {spec.ordinary[1]})")
        if spec.period:
            future = [y for y in _years(new[spec.period][in_new]) if y > today.year]
            if future:
                broken.append(f"{name}: a period in {max(future)}{label}, after {today.year}")
            then, now_year = _years(old[spec.period][in_old]), _years(new[spec.period][in_new])
            if then and now_year and max(now_year) < max(then):
                needs.append(f"{name}: the period{label} is {max(now_year)}, older than the published {max(then)}")
    gone = old[list(spec.key)].merge(new[list(spec.key)], how="left", indicator=True)
    gone = int((gone._merge == "left_only").sum())
    if gone:
        needs.append(f"{name}: {gone:,} published rows vanished")
    return broken, needs
