"""Figures by parish, the finest area Statistics Denmark publishes them for.

A parish lies in one municipality (``places.py``), so a municipality is the sum of its parishes. The
comparisons on the page are added up from these same counts, never taken from another table, so a parish,
its municipality and Denmark are always measured the same way. A share is taken of the residents who could
have been in it: not of those for whom the answer is "not stated".

A parish can be small, and then a share jumps from year to year on a handful of people: below ``MIN_BASE``
residents the page shows the count and no share. Shapes what ``extract.py`` downloads. No network access here.
"""

import io

import pandas as pd

import places
from weather import Bad

FROM_2016 = [">=2016"]
# File -> (table, selection). A variable left out of a selection is summed by Statistics Denmark.
QUERIES = {
    "parish_population.csv": ("SOGN1", {"SOGN": ["*"], "Tid": FROM_2016}),
    "parish_age.csv": ("KMGALDER", {"SOGN": ["*"], "KØN": ["TOT"], "Tid": FROM_2016}),
    "parish_work.csv": ("KMSTA005", {"SOGN": ["*"], "SOCIO": ["*"], "Tid": FROM_2016}),
    "parish_education.csv": ("KMST007A", {"SOGN": ["*"], "UDDANNELSEF": ["*"], "Tid": FROM_2016}),
    "parish_commute.csv": ("KMSTA009", {"SOGN": ["*"], "PENDLING": ["*"], "Tid": FROM_2016}),
}
FILES = list(QUERIES)
TABLES = tuple(table for table, _ in QUERIES.values())
DIM, FACT = "dim_parish.csv", "fact_parish.csv"
MEASURES = ("population", "age", "employed", "higher", "jobs")
MIN_BASE = 300
# Statistics Denmark's codes: employed, unemployed, outside the labour force (004 is "not stated").
STATED_WORK, EMPLOYED = ("001", "002", "003"), "001"
# Short cycle higher education up to PhD; H90 is "not stated".
HIGHER, NOT_STATED = ("H40", "H50", "H60", "H70", "H80"), "H90"
NIGHT, DAY = "10", "40"  # residents in work, and jobs located in the parish


def _cells(text: str, name: str) -> pd.DataFrame:
    frame = pd.read_csv(io.StringIO(text.lstrip("﻿")), sep=";", dtype=str)
    if not {"SOGN", "TID", "INDHOLD"} <= set(frame.columns):
        raise Bad(f"{name} has lost a column")
    frame["people"] = pd.to_numeric(frame.INDHOLD, errors="coerce")  # ".." is not known
    frame["year"] = frame.TID.str[:4].astype(int)
    return frame.rename(columns={"SOGN": "parish"})


def _part(cells: pd.DataFrame, column: str, of: tuple, part: tuple) -> pd.DataFrame:
    """100 * (the people in ``part``) / (the people in ``of``), with that base, per parish and year."""
    base = cells[cells[column].isin(of)].groupby(["parish", "year"]).people.sum(min_count=1)
    top = cells[cells[column].isin(part)].groupby(["parish", "year"]).people.sum(min_count=1)
    found = pd.concat([base.rename("base"), top.rename("top")], axis=1)
    found = found[found.base > 0].dropna()
    return found.assign(value=100 * found.top / found.base)[["value", "base"]].reset_index()


def shape(raw: dict[str, str], parish_values: str, postcode_values: str,
          municipalities: set[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The parishes, and one row per parish, year and measure: its value and the residents it is taken of."""
    named = places._parishes(parish_values, places.municipality_codes(postcode_values), municipalities,
                             with_code=True)
    dim = pd.DataFrame(named, columns=["parish", "name", "area_code"])
    population = _cells(raw["parish_population.csv"], "parish_population.csv").dropna(subset=["people"])
    population = population[population.people > 0]
    people = population[["parish", "year"]].assign(value=population.people, base=population.people)

    age = _cells(raw["parish_age.csv"], "parish_age.csv").dropna(subset=["people"])
    age = age.merge(people[["parish", "year", "base"]], on=["parish", "year"])
    age = age[["parish", "year"]].assign(value=age.people, base=age.base)

    work = _cells(raw["parish_work.csv"], "parish_work.csv")
    education = _cells(raw["parish_education.csv"], "parish_education.csv")
    commute = _cells(raw["parish_commute.csv"], "parish_commute.csv")
    stated = tuple(sorted(set(education.UDDANNELSEF) - {NOT_STATED}))
    parts = {
        "population": people,
        "age": age,
        "employed": _part(work, "SOCIO", STATED_WORK, (EMPLOYED,)),
        "higher": _part(education, "UDDANNELSEF", stated, HIGHER),
        # Jobs located in the parish for every 100 of its residents in work.
        "jobs": _part(commute, "PENDLING", (NIGHT,), (DAY,)),
    }
    facts = pd.concat([part.assign(measure=key) for key, part in parts.items()], ignore_index=True)
    facts = facts[facts.parish.isin(set(dim.parish))]
    facts["base"] = facts.base.astype(int)
    facts["value"] = facts.value.round(2)
    dim = dim[dim.parish.isin(set(facts.parish))]
    return (dim.sort_values("parish").reset_index(drop=True),
            facts[["parish", "year", "measure", "value", "base"]]
            .sort_values(["parish", "measure", "year"]).reset_index(drop=True))


def together(facts: pd.DataFrame, parishes: set[str]) -> pd.DataFrame:
    """Several parishes taken as one, by measure and year: counts added, the rest weighted by its base."""
    held = facts[facts.parish.isin(parishes)]
    summed = held.assign(weighted=held.value * held.base).groupby(["measure", "year"])[["weighted", "base"]].sum()
    value = summed.weighted / summed.base
    count = summed.index.get_level_values("measure") == "population"
    value[count] = summed.base[count]
    return pd.DataFrame({"value": value, "base": summed.base})


def shown(value: float, base: float, measure: str) -> float | None:
    """What the page writes: a count always, anything else only when enough residents stand behind it."""
    return value if measure == "population" or base >= MIN_BASE else None


def check(dim: pd.DataFrame, facts: pd.DataFrame, municipalities: set[str], least: int = 1500) -> None:
    """Enough parishes, every municipality reached, every measure present once and within its range."""
    if len(dim) < least or dim.parish.duplicated().any():
        raise Bad(f"{len(dim)} parishes, or one listed twice")
    if set(dim.area_code) != municipalities:
        raise Bad(f"the parishes do not reach the municipalities: {sorted(set(dim.area_code) ^ municipalities)}")
    if facts.duplicated(["parish", "year", "measure"]).any():
        raise Bad("a parish figure is given twice")
    missing = set(MEASURES) - set(facts.measure)
    if missing:
        raise Bad(f"no figure for the measure {sorted(missing)}")
    share = facts.measure.isin(["employed", "higher"])
    if not facts.value[share].between(0, 100).all() or not facts.value[facts.measure == "age"].between(1, 100).all() \
            or (facts.value < 0).any():
        raise Bad("a parish figure lies outside its range")
