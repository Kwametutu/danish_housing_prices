"""DMI's weather records and Energinet's solar and wind capacity.

Shapes the files ``extract.py`` downloads. No network access here.
"""

import io

import pandas as pd

# DMI's parameter -> (our measure, bounds that catch a changed unit for one year)
PARAMETERS = {
    "mean_temp": ("temperature", 3, 15),
    "acc_precip": ("rain", 200, 2000),
    "bright_sunshine": ("sunshine", 800, 3000),
    "no_frost_days": ("frost_days", 0, 250),
    "no_summer_days": ("summer_days", 0, 150),
}
WEATHER_FILE, POWER_FILE = "dmi_climate.csv", "energinet_capacity.csv"
FILES = (WEATHER_FILE, POWER_FILE)
COUNTRY = "0000"  # how our bronze file marks the figure for all Denmark
FIRST_YEAR = 1992  # DMI's yearly municipal figures begin here
AVERAGED = 10  # years behind each figure about an area
MUNICIPALITIES = 98  # fewer than this in a year means part of the answer is missing
POWER_COLUMNS = {"SolarPowerCapacity": "solar_mw", "OnshoreWindCapacity": "wind_mw"}


class Bad(Exception):
    """An answer that must not be used."""


def _table(raw: dict[str, str], name: str, columns: list[str]) -> pd.DataFrame:
    text = raw.get(name, "").lstrip("﻿").lstrip()
    if not text or text.startswith(("<", "{")):
        raise Bad(f"{name} is empty or not a table")
    frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
    lost = [c for c in columns if c not in frame.columns]
    if lost:
        raise Bad(f"{name} has lost the column {', '.join(lost)}")
    return frame


def _code(number: pd.Series) -> pd.Series:
    """DMI writes 0461, the rest of this project 461; all Denmark is 000 everywhere."""
    return number.str.lstrip("0").str.zfill(3)


def yearly(raw: dict[str, str]) -> pd.DataFrame:
    """One row per area, measure and year: area_code, measure, year, value."""
    frame = _table(raw, WEATHER_FILE, ["municipalityId", "parameterId", "year", "value"])
    unknown = set(frame.parameterId) - set(PARAMETERS)
    lost = set(PARAMETERS) - set(frame.parameterId)
    if lost or unknown:
        raise Bad(f"{WEATHER_FILE} is missing {', '.join(sorted(lost)) or 'nothing'} "
                  f"and holds {', '.join(sorted(unknown)) or 'nothing'} unasked")
    value = pd.to_numeric(frame.value, errors="coerce")
    year = pd.to_numeric(frame.year, errors="coerce")
    if value.isna().any() or year.isna().any():
        raise Bad(f"{WEATHER_FILE} holds values that are not numbers")
    if frame.duplicated(["municipalityId", "parameterId", "year"]).any():
        raise Bad(f"{WEATHER_FILE} gives a figure twice")
    table = pd.DataFrame({
        "area_code": _code(frame.municipalityId),
        "measure": frame.parameterId.map({p: m for p, (m, _, _) in PARAMETERS.items()}),
        "year": year.astype(int),
        "value": value,
    })
    last = int(table.year.max())
    for parameter, (measure, low, high) in PARAMETERS.items():
        part = table[table.measure == measure]
        bad = part[(part.value < low) | (part.value > high)]
        if len(bad):
            raise Bad(f"{parameter}: {bad.value.iloc[0]} for area {bad.area_code.iloc[0]} in "
                      f"{bad.year.iloc[0]} is outside {low} to {high}")
        towns = part[part.area_code != "000"]
        found = towns.groupby("year").area_code.nunique().reindex(range(last - AVERAGED + 1, last + 1))
        if found.isna().any() or (found < MUNICIPALITIES).any():
            year_short = found.index[found.fillna(0) < MUNICIPALITIES][0]
            raise Bad(f"{parameter}: municipalities missing in {year_short}")
    return table.sort_values(["area_code", "measure", "year"], ignore_index=True)


def power(raw: dict[str, str]) -> tuple[pd.DataFrame, str]:
    """Solar and onshore wind capacity by area, in MW, and the month they are for."""
    frame = _table(raw, POWER_FILE, ["Month", "MunicipalityNo", *POWER_COLUMNS])
    if frame.Month.nunique() != 1:
        raise Bad(f"{POWER_FILE} holds more than one month")
    if frame.duplicated("MunicipalityNo").any():
        raise Bad(f"{POWER_FILE} gives a municipality twice")
    numbers = {new: pd.to_numeric(frame[old], errors="coerce") for old, new in POWER_COLUMNS.items()}
    table = pd.DataFrame({"area_code": frame.MunicipalityNo.str.zfill(3), **numbers})
    if table[list(POWER_COLUMNS.values())].isna().any().any():
        raise Bad(f"{POWER_FILE} holds values that are not numbers")
    if len(table) < MUNICIPALITIES:
        raise Bad(f"{POWER_FILE}: only {len(table)} municipalities")
    values = table[list(POWER_COLUMNS.values())]
    if (values < 0).any().any() or not 500 < table.solar_mw.sum() < 100_000:
        raise Bad(f"{POWER_FILE}: the capacity of all Denmark is not plausible")
    return table.set_index("area_code"), str(frame.Month.iloc[0])[:7]


def indicators(raw: dict[str, str], people: pd.Series) -> dict[str, tuple[pd.Series, str]]:
    """Our measures by area: each a series and the period it covers.

    ``people`` is the number of residents by area code.
    """
    table = yearly(raw)
    last = int(table.year.max())
    window = table[table.year > last - AVERAGED]
    found = {}
    for measure, part in window.groupby("measure"):
        grouped = part.groupby("area_code").value
        # An area short of a year has no ten-year average.
        average = grouped.mean().where(grouped.count() == AVERAGED).dropna()
        found[measure] = (average, f"{last - AVERAGED + 1} to {last}")
    capacity, month = power(raw)
    # All Denmark includes what Energinet books on no municipality.
    capacity.loc["000"] = capacity.sum()
    for column, key in (("solar_mw", "solar_power"), ("wind_mw", "wind_power")):
        # MW to kW, per 1,000 residents.
        found[key] = ((capacity[column] * 1000 / people * 1000).dropna(), month)
    return found
