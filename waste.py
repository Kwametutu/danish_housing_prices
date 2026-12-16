"""Household waste by municipality, and the test that decides whether it may be shown.

Statistics Denmark's household-waste tables (``LABY24`` tonnes by treatment and kind of waste,
``LABY25`` key figures) give a figure for each municipality, but waste is treated in other
municipalities and a recycling centre serves several, so a single municipality's figure is less
precise than a group's, and the municipal figures were first compiled in 2023 (the publisher's
documentation). They jump from year to year (in 2023 one municipality's household waste was 57 kg
per resident and another's 1,379).

The gate, written before the figures were built (proposal of 16 December 2026, section 4): after
pooling three years, at least 90 of 97 municipalities must change by 25% or less from one pooled
period to the next, on each measure, and every kg-per-resident value must lie between the 1st and
99th percentile of the five municipality-group values. While the gate fails only the five groups,
which the publisher says are reliable, are shown.
"""

import math
from typing import NamedTuple

import numpy as np
import pandas as pd

import context
from i18n import mark

YEARS = 3                # years in one pooled period
PERIODS = 3              # pooled periods held side by side: two changes are tested
LIMIT = 0.25             # the most a municipality may change from one pooled period to the next
STABLE = (90, 97)        # at least this share of the municipalities must stay within the limit
BAND = (1, 99)           # percentiles of the group values that every kg-per-resident value must lie within
FACT, GATE = "fact_waste.csv", "fact_waste_gate.csv"
GROUPS = ["1", "2", "3", "4", "5"]  # Statistics Denmark's municipality groups, by KOMGRP code
GROUP_NAMES = {
    "1": mark("Capital municipalities"), "2": mark("Metropolitan municipalities"),
    "3": mark("Provincial municipalities"), "4": mark("Commuter municipalities"),
    "5": mark("Rural municipalities"),
}
COUNTRY = "000"
# measure -> (name, unit)
MEASURES = {
    "waste_kg": (mark("Household waste"), mark("kg per resident")),
    "recycling": (mark("Waste sent for recycling"), mark("% of household waste")),
    "incineration": (mark("Waste sent for incineration"), mark("% of household waste")),
    "mixed": (mark("Mixed municipal waste"), mark("% of household waste")),
}


class Measure(NamedTuple):
    values: pd.DataFrame            # area by year
    weights: pd.DataFrame | None    # tonnes behind a share, by area and year


def needed(count: int) -> int:
    """How many of ``count`` municipalities must be stable: 90 of 97, scaled up to the whole."""
    return math.ceil(count * STABLE[0] / STABLE[1])


def pooled_periods(years, size: int = YEARS, count: int = PERIODS) -> list[list[int]]:
    """The latest ``count`` periods of ``size`` years, side by side and not overlapping."""
    years = sorted(years)
    last = len(years)
    periods = [years[last - size * (k + 1): last - size * k] for k in range(count)]
    return [p for p in reversed(periods) if len(p) == size]


def pool(values: pd.DataFrame, years: list[int], weights: pd.DataFrame | None = None) -> pd.Series:
    """One figure per area for the pooled years; missing if any of the years is.

    A share is weighted by the tonnes behind each year (the pooled share), a figure per resident
    is the plain mean.
    """
    part = values.reindex(columns=years)
    if weights is None:
        found = part.mean(axis=1, skipna=False)
    else:
        w = weights.reindex(index=part.index, columns=years)
        found = (part * w).sum(axis=1, min_count=len(years)) / w.sum(axis=1, min_count=len(years))
    return found.where(part.notna().all(axis=1))


def band(groups: pd.Series) -> tuple[float, float]:
    """The 1st to 99th percentile of the group values."""
    return float(np.percentile(groups.dropna(), BAND[0])), float(np.percentile(groups.dropna(), BAND[1]))


def gate(measures: dict[str, Measure | pd.DataFrame], municipalities: list[str],
         groups: list[str] = GROUPS) -> pd.DataFrame:
    """One row per test: measure, test, from, to, municipalities, within, needed, passed."""
    rows = []
    for key, measure in measures.items():
        values, weights = (measure.values, measure.weights) if isinstance(measure, Measure) else (measure, None)
        periods = pooled_periods([y for y in values.columns])
        pooled = [pool(values.reindex(municipalities), p, weights.reindex(municipalities) if weights is not None else None)
                  for p in periods]
        for (a, pa), (b, pb) in zip(zip(periods, pooled), zip(periods[1:], pooled[1:])):
            move = (pb / pa.where(pa > 0) - 1).abs()
            have = int(move.notna().sum())
            within = int((move <= LIMIT).sum())
            rows.append({"measure": key, "test": "change", "from": f"{a[0]}-{a[-1]}", "to": f"{b[0]}-{b[-1]}",
                         "municipalities": have, "within": within, "needed": needed(have),
                         "passed": within >= needed(have)})
        if key == "waste_kg" and periods:
            latest = periods[-1]
            low, high = band(pool(values.reindex(groups), latest))
            mine = pooled[-1].dropna()
            inside = int(((mine >= low) & (mine <= high)).sum())
            rows.append({"measure": key, "test": "band", "from": f"{latest[0]}-{latest[-1]}",
                         "to": f"{latest[0]}-{latest[-1]}", "municipalities": len(mine), "within": inside,
                         "needed": len(mine), "passed": inside == len(mine) and len(mine) > 0,
                         "low": low, "high": high})
    return pd.DataFrame(rows, columns=["measure", "test", "from", "to", "municipalities", "within",
                                       "needed", "passed", "low", "high"])


def passed(table: pd.DataFrame) -> bool:
    """The gate passes only if there is something tested and every test passed."""
    return bool(len(table)) and bool(table.passed.all())


def _wide(frame: pd.DataFrame, area: str = "KOMGRP", **chosen) -> pd.DataFrame:
    """Area by year (the figure of the rows matching ``chosen``)."""
    for column, wanted in chosen.items():
        frame = frame[frame[column] == wanted]
    return frame.pivot(index=area, columns="TID", values="value").rename(columns=int)


def measures(raw: dict[str, str]) -> dict[str, Measure]:
    """The four measures by area (the country, the five groups and every municipality) and year."""
    keys = context._read(raw, "laby25.csv")
    tonnes = context._read(raw, "laby24.csv")
    total = _wide(tonnes, BEHANDLING="TOT", AFFFRAK="TOTHHAFFALD")
    share = lambda part: part / total * 100
    return {
        "waste_kg": Measure(_wide(keys, BNØGLE="AFFALDIND"), None),
        "recycling": Measure(share(_wide(tonnes, BEHANDLING="GENANV", AFFFRAK="TOTHHAFFALD")), total),
        "incineration": Measure(share(_wide(tonnes, BEHANDLING="FORBRND", AFFFRAK="TOTHHAFFALD")), total),
        "mixed": Measure(share(_wide(tonnes, BEHANDLING="TOT", AFFFRAK="A")), total),
    }


def build(raw: dict[str, str], municipalities: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``fact_waste`` (area, measure, year, value) and ``fact_waste_gate`` (``gate``'s rows).

    A municipality's figures are published only when the gate passes; until then the file holds
    the country and the five groups, which Statistics Denmark says are reliable.
    """
    found = measures(raw)
    table = gate(found, municipalities)
    shown = municipalities if passed(table) else []
    rows = []
    for key, measure in found.items():
        keep = measure.values.reindex([COUNTRY, *GROUPS, *shown])
        long = keep.stack().rename("value").reset_index()
        long.columns = ["area_code", "year", "value"]
        rows.append(long.assign(measure=key))
    fact = pd.concat(rows, ignore_index=True)[["area_code", "measure", "year", "value"]]
    fact["value"] = fact.value.round(3)
    fact = fact.sort_values(["measure", "area_code", "year"], ignore_index=True)
    return fact, table
