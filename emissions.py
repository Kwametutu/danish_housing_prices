"""Greenhouse gas emissions by municipality: each source's figures per resident, never joined into one series.

Climate TRACE models emissions source by source and places each where the source stands: an airport or
a power station counts in its own municipality. These are not an official Danish inventory and not the
consumption of residents. ``scripts/build_climate_trace.py`` writes the estimates by sector to
``data/reference``; this divides them by Statistics Denmark's residents. Totals are net: what forests and
land take up is taken off. No network access here.
"""

from typing import NamedTuple

import pandas as pd

from weather import Bad

class Source(NamedTuple):
    """One publisher's estimates: ``data/reference/<name>.csv`` and ``<name>_source.json``."""

    name: str
    years: tuple[int, ...]


# KL's climate accounts for the municipalities. Its method changed for 2022 (heat and power), so the
# years before and after are not one series. Climate TRACE has nothing by municipality before 2021.
KL = Source("klimaregnskabet", (2018, 2019, 2020, 2021, 2022, 2023, 2024))
TRACE = Source("climate_trace", (2021, 2022, 2023, 2024))
SOURCES = (KL, TRACE)  # the order of the charts
KL_METHOD_FROM = 2022
FACT = "fact_emissions.csv"
LAND = "forestry-and-land-use"
ALL = "total"  # the sector of a source that publishes only a total
COUNTRY = "000"
PLAUSIBLE = (-60.0, 200.0)  # tonnes CO2e per resident; outside this the unit or the source is wrong
TYPICAL = (1.0, 40.0)  # the middle municipality's figure in a year
COLUMNS = ["source", "area_code", "year", "tonnes", "residents", "per_resident", "top_sector", "top_share"]


def shape(source: Source, estimates: pd.DataFrame, history: pd.DataFrame,
          municipalities: set[str]) -> pd.DataFrame:
    """One row per municipality and year, and one per year for all of them added up (``000``)."""
    file = f"{source.name}.csv"
    if estimates.duplicated(["area_code", "year", "sector"]).any():
        raise Bad(f"{file} gives a figure twice")
    mine = estimates[estimates.area_code.isin(municipalities) & estimates.year.isin(source.years)]
    wanted = {(town, year) for town in municipalities for year in source.years}
    missing = sorted(wanted - set(zip(mine.area_code, mine.year)))
    if missing:
        raise Bad(f"{file} lacks {len(missing)} municipality-years, e.g. {missing[0]}")
    by_sector = pd.concat([mine, mine.assign(area_code=COUNTRY)]) \
        .groupby(["area_code", "year", "sector"], as_index=False).tonnes.sum()
    total = by_sector.groupby(["area_code", "year"]).tonnes.sum()
    # The largest source and its share of what is emitted, where the publisher gives sectors.
    emitted = by_sector[(by_sector.sector != LAND) & (by_sector.sector != ALL) & (by_sector.tonnes > 0)]
    gross = emitted.groupby(["area_code", "year"]).tonnes.sum()
    top = emitted.sort_values(["tonnes", "sector"], ascending=[False, True]) \
        .drop_duplicates(["area_code", "year"]).set_index(["area_code", "year"])

    people = history[(history.indicator == "population") & history.area_code.isin(municipalities)
                     & history.year.isin(source.years)]
    absent = sorted(wanted - set(zip(people.area_code, people.year)))
    if absent:
        raise Bad(f"no residents for {len(absent)} municipality-years, e.g. {absent[0]}")
    residents = pd.concat([people, people.assign(area_code=COUNTRY)]).groupby(["area_code", "year"]).value.sum()

    residents = residents.reindex(total.index)
    found = pd.DataFrame({"source": source.name, "tonnes": total.round(1), "residents": residents.astype(int),
                          "per_resident": (total / residents).round(3),
                          "top_sector": top.sector.reindex(total.index),
                          "top_share": (100 * top.tonnes.reindex(total.index) / gross.reindex(total.index)).round(1)},
                         index=total.index)
    return found.reset_index()[COLUMNS]


def check(facts: pd.DataFrame, municipalities: set[str]) -> None:
    """Every municipality in every year of every source, once, with a figure on the right scale."""
    for source in SOURCES:
        mine = facts[(facts.source == source.name) & facts.area_code.isin(municipalities)]
        if mine.duplicated(["area_code", "year"]).any() or len(mine) != len(municipalities) * len(source.years) \
                or set(mine.year) != set(source.years):
            raise Bad(f"{FACT} does not hold every municipality once per year of {source.name}")
        middle = mine.groupby("year").per_resident.median()
        if not mine.per_resident.between(*PLAUSIBLE).all() or not middle.between(*TYPICAL).all():
            raise Bad(f"{FACT}: {source.name} gives a figure per resident on the wrong scale")
