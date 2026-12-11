"""Shape Statistics Denmark's property figures and read the committed files.

No network access here: ``extract.py`` downloads, this module shapes and reads.
"""

import io
import json
import math
import re
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent / "data"
BRONZE = DATA / "bronze"
GOLD = DATA / "gold"

# WHAT THE DASHBOARD COVERS is defined here and nowhere else. To add part of the country:
# add its provinces to PROVINCES (and its areas to AREAS and GROUPS), then run
# `uv run python pipeline.py` and `scripts/build_map.py`.

# Province -> (group its municipalities are listed under, the region around it).
PROVINCES = {
    "01": ("Greater Copenhagen", "084"),
    "02": ("Greater Copenhagen", "084"),
    "03": ("Greater Copenhagen", "084"),
    "04": ("Bornholm", "084"),
    "05": ("Zealand", "085"),
    "06": ("Zealand", "085"),
    "07": ("Funen", "083"),
    "08": ("South Jutland", "083"),
    "09": ("East Jutland", "082"),
    "10": ("West Jutland", "082"),
    "11": ("North Jutland", "081"),
}
# The parts of the country a reader can narrow to: key used in links -> group
GROUPS = {"gc": "Greater Copenhagen", "zealand": "Zealand", "funen": "Funen",
          "south-jutland": "South Jutland", "east-jutland": "East Jutland",
          "west-jutland": "West Jutland", "north-jutland": "North Jutland"}

# Wider areas shown: Statistics Denmark area code -> (name, group shown to the reader)
AREAS = {
    "000": ("All Denmark", "Denmark"),
    "01": ("City of Copenhagen", "Greater Copenhagen"),
    "02": ("Copenhagen environs", "Greater Copenhagen"),
    "03": ("North Zealand", "Greater Copenhagen"),
    "084": ("Capital Region (including Bornholm)", "Capital Region"),
    "04": ("Bornholm", "Capital Region"),
    "085": ("Region Zealand", "Zealand"),
    "05": ("East Zealand", "Zealand"),
    "06": ("West and South Zealand", "Zealand"),
    "083": ("Region of Southern Denmark", "Southern Denmark"),
    "07": ("All of Funen", "Funen"),
    "08": ("All of South Jutland", "South Jutland"),
    "082": ("Central Denmark Region", "Central Denmark"),
    "09": ("All of East Jutland", "East Jutland"),
    "10": ("All of West Jutland", "West Jutland"),
    "081": ("North Denmark Region", "North Jutland"),
    "11": ("All of North Jutland", "North Jutland"),
}
# One name per kind of home on every page; each publisher's own wording is on the About view.
PROPERTY_TYPES = {"0111": "Houses", "2103": "Flats", "0801": "Holiday homes"}
KEY = ["area_code", "property_code", "year", "quarter"]


def _read(text: str) -> pd.DataFrame:
    """Read one semicolon-separated StatBank answer, keeping codes as text."""
    frame = pd.read_csv(io.StringIO(text.lstrip("﻿")), sep=";", dtype=str)
    return frame.rename(columns={"OMRÅDE": "area_code", "EJENDOMSKATE": "property_code"})


def _wide(frame: pd.DataFrame, measure: str, names: dict[str, str]) -> pd.DataFrame:
    """Turn the long answer into one column per measure; ``..`` becomes missing."""
    frame = frame.assign(value=pd.to_numeric(frame["INDHOLD"], errors="coerce"))
    index = ["area_code", "property_code", "TID"]
    wide = frame.pivot(index=index, columns=measure, values="value")
    return wide.rename(columns=names).reindex(columns=list(names.values()))


def silver(ej56: str, ejen77: str) -> dict[str, pd.DataFrame]:
    """Each StatBank answer as one typed table, a column per measure."""
    return {
        "ej56": _wide(_read(ej56), "TAL", {"100": "price_index", "310": "yoy_change_pct"}).reset_index(),
        "ejen77": _wide(
            _read(ejen77), "BNØGLE", {"2": "sales_in_price", "3": "avg_price_dkk_thousand"}
        ).reset_index(),
    }


def shape(ej56: str, ejen77: str) -> pd.DataFrame:
    """Join the price index (EJ56) and the average price (EJEN77).

    Parameters
    ----------
    ej56, ejen77 : str
        StatBank answers in BULK format with codes as values.

    Returns
    -------
    pandas.DataFrame
        One row per area, property type and quarter, sorted by those keys.
    """
    tables = silver(ej56, ejen77)
    keys = ["area_code", "property_code", "TID"]
    index, prices = (tables[name].set_index(keys) for name in ("ej56", "ejen77"))
    fact = index.join(prices, how="outer").reset_index()
    # With no sale behind it, an average price is published as 0: it is missing.
    no_price = (fact.sales_in_price == 0) | (fact.avg_price_dkk_thousand == 0)
    fact.loc[no_price, "avg_price_dkk_thousand"] = math.nan
    period = fact.pop("TID").str.split("K", expand=True).astype(int)
    fact.insert(2, "year", period[0])
    fact.insert(3, "quarter", period[1])
    # Statistics Denmark: the most recent four quarters are preliminary.
    order = fact.year * 4 + fact.quarter
    fact["preliminary"] = order > order.max() - 4
    fact["sales_in_price"] = fact.sales_in_price.astype("Int64")
    return fact.sort_values(KEY, ignore_index=True)


def municipalities(nuts: str) -> dict[str, list[str]]:
    """Municipalities in each region and province of the NUTS classification."""
    frame = pd.read_csv(io.StringIO(nuts.lstrip("﻿")), sep=";", dtype={"CODE": str})
    members: dict[str, list[str]] = {}
    parents: dict[int, str] = {}
    for row in frame.itertuples():
        if row.LEVEL < 3:
            parents[row.LEVEL] = row.CODE
            members[row.CODE] = []
        else:
            for code in parents.values():
                members[code].append(row.TITLE)
    return members


def load() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Read the committed fact table, area table and source record."""
    text = {"area_code": str, "property_code": str, "municipalities": str}
    fact = pd.read_csv(GOLD / "fact_housing_prices.csv", dtype=text)
    areas = pd.read_csv(GOLD / "dim_area.csv", dtype=text)
    sources = json.loads((GOLD / "sources.json").read_text(encoding="utf-8"))
    return fact, areas, sources


def alone(values: pd.Series) -> pd.Series:
    """True where a figure has no neighbour, so a line alone would not draw it."""
    held = values.notna()
    return held & ~held.shift(1, fill_value=False) & ~held.shift(-1, fill_value=False)


_SIGN_ON_ZERO = re.compile(r"(?<![\d.])[+\-−](?=0(?:\.0+)?(?![\d.]))")


def fmt(value, pattern: str) -> str:
    """Format a figure, or give a dash when it is missing (never zero).

    A change that rounds to nothing is written 0, never -0 or +0.
    """
    if value is None or pd.isna(value):
        return "—"
    return _SIGN_ON_ZERO.sub("", pattern.format(value))


def signed(value: float, decimals: int = 0, unit: str = "%") -> str:
    """A change with its sign, such as +3%; one that rounds to nothing is a plain 0%."""
    return fmt(value, "{:+,." + str(decimals) + "f}") + unit
