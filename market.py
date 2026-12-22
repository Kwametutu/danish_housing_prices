"""Finans Danmark's square metre prices, sales and time on market.

Parses the PC-Axis files that ``extract.py`` downloads and reads the committed tables.
No network access here.
"""

import itertools
import json
import math
import re

import pandas as pd

import housing

# Finans Danmark property category -> the code used across this project
PROPERTY_CODES = {"1": "0111", "2": "2103", "3": "0801"}
PROPERTY_TYPES = housing.PROPERTY_TYPES
PROVINCE_GROUPS = {code: group for code, (group, _) in housing.PROVINCES.items()}
KEY = ["area_code", "property_code", "year", "quarter"]
# The English price tables translate two place names that nobody translates.
OWN_NAMES = {"430": "Faaborg-Midtfyn", "480": "Nordfyns",
             "751": "Aarhus"}  # the official name since 2011, as Statistics Denmark writes it; the price file still says Århus
_STATEMENT = re.compile(r'((?:"[^"]*"|[^;"])+);')
_ITEM = re.compile(r'"([^"]*)"|(,)')


def _statements(text: str) -> dict[str, str]:
    found = {}
    for match in _STATEMENT.finditer(text):
        name, _, value = match.group(1).strip().partition("=")
        found[name] = value
    return found


def _strings(value: str) -> list[str]:
    """A comma-separated list of quoted strings; one string may span lines."""
    items, joining = [], False
    for text, comma in _ITEM.findall(value):
        if comma:
            joining = False
        elif joining:
            items[-1] += text
        else:
            items.append(text)
            joining = True
    return items


def parse_px(text: str) -> pd.DataFrame:
    """One row per cell of a PC-Axis file, with the codes of each variable.

    Parameters
    ----------
    text : str
        The file as downloaded.

    Returns
    -------
    pandas.DataFrame
        A column per variable (named as in the file) and ``value``; a cell that
        is not a number (``..``) is missing.
    """
    statements = _statements(text)
    variables = _strings(statements["STUB"]) + _strings(statements["HEADING"])
    codes = [_strings(statements[f'CODES("{name}")']) for name in variables]
    cells = pd.DataFrame(list(itertools.product(*codes)), columns=variables)
    data = [item.strip('"') for item in statements["DATA"].split()]
    if len(data) != len(cells):
        raise ValueError(f"{len(data)} figures for {len(cells)} cells")
    cells["value"] = pd.to_numeric(pd.Series(data), errors="coerce")
    return cells


def data_tokens(text: str) -> list[str]:
    """The cells of a PC-Axis file exactly as written."""
    return _statements(text)["DATA"].split()


def names(text: str) -> dict[str, str]:
    """Area code -> area name, as the file gives them."""
    statements = _statements(text)
    return dict(
        zip(_strings(statements['CODES("area")']), _strings(statements['VALUES("area")']))
    )


def released(text: str) -> str:
    """The release date of the table, as ``YYYY-MM-DD``."""
    stamp = _strings(_statements(text)["LAST-UPDATED"])[0]
    return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"


def _measure(texts: list[str], name: str) -> pd.Series:
    cells = pd.concat([parse_px(text) for text in texts], ignore_index=True)
    period = cells["time"].str.split("K", expand=True).astype(int)
    index = pd.MultiIndex.from_arrays(
        [
            cells["area"].replace({"00": "000"}),
            cells["property category"].map(PROPERTY_CODES),
            period[0],
            period[1],
        ],
        names=KEY,
    )
    return pd.Series(cells["value"].to_numpy(), index=index, name=name)


def silver(price: list[str], sales: list[str], days: list[str]) -> dict[str, pd.DataFrame]:
    """Each Finans Danmark table as one typed table."""
    return {
        "bm010": _measure(price, "price_per_m2").sort_index().reset_index(),
        "bm020": _measure(sales, "sales").sort_index().reset_index(),
        "bm030": _measure(days, "days_on_market").sort_index().reset_index(),
    }


def shape(price: list[str], sales: list[str], days: list[str]) -> pd.DataFrame:
    """Join price per square metre (BM010), sales (BM020) and days (BM030)."""
    columns = [
        _measure(price, "price_per_m2"),
        _measure(sales, "sales"),
        _measure(days, "days_on_market"),
    ]
    fact = pd.concat(columns, axis=1, join="outer").reset_index()
    fact.loc[fact.price_per_m2 == 0, "price_per_m2"] = math.nan
    # 0 days is how the table marks no figure: it never comes with a price, and the
    # shortest real average is weeks long.
    fact.loc[fact.days_on_market == 0, "days_on_market"] = math.nan
    # Figures are recalculated for a year, then final.
    order = fact.year * 4 + fact.quarter
    fact["preliminary"] = order > order.max() - 4
    for column in ("price_per_m2", "sales", "days_on_market"):
        fact[column] = fact[column].astype("Int64")
    return fact.sort_values(KEY, ignore_index=True)


def latest(fact: pd.DataFrame, property_code: str) -> pd.DataFrame:
    """The newest quarter of every area, with the change on a year before.

    ``change_1y`` is our own calculation, in per cent, from the same quarter of the
    previous year; it is missing when either price is.
    """
    chosen = fact[fact.property_code == property_code]
    order = chosen.year * 4 + chosen.quarter
    now = chosen[order == order.max()].copy()
    before = chosen[order == order.max() - 4].set_index("area_code").price_per_m2
    now["change_1y"] = (
        now.price_per_m2.astype("float64")
        / now.area_code.map(before).astype("float64")
        - 1
    ) * 100
    return now


def yearly(fact: pd.DataFrame, property_code: str, year: int) -> pd.DataFrame:
    """Each area over one calendar year, shaped as ``latest`` with ``quarter`` 0.

    As for a postcode's year: the price is the average of the published quarters, each weighted by the
    homes sold in it, with a floor of five (a price rests on five sales or more). Sales are summed. That
    is our calculation; Finans Danmark publishes quarters.
    """
    chosen = fact[fact.property_code == property_code]

    def one(wanted: int) -> pd.DataFrame:
        part = chosen[chosen.year == wanted]
        areas = part.groupby("area_code")

        def weighted(column: str) -> pd.Series:
            known = part.dropna(subset=[column])
            weight = known.sales.astype("float64").clip(lower=5)
            total = (known[column].astype("float64") * weight).groupby(known.area_code).sum(min_count=1)
            return total / weight.where(known[column].notna()).groupby(known.area_code).sum(min_count=1)

        return pd.DataFrame({"price_per_m2": weighted("price_per_m2"), "sales": areas.sales.sum(min_count=1),
                             "days_on_market": weighted("days_on_market"),
                             "preliminary": areas.preliminary.max()}, index=pd.Index(areas.size().index))

    now, before = one(year), one(year - 1)
    now["change_1y"] = (now.price_per_m2 / before.price_per_m2.reindex(now.index) - 1) * 100
    return now.assign(year=year, quarter=0, property_code=property_code)


def recent(fact: pd.DataFrame, property_code: str, year: int, quarter: int, quarters: int = 4) -> pd.DataFrame:
    """Each area's latest published price per m² within the ``quarters`` up to and including ``year`` Q``quarter``.

    Finans Danmark withholds a quarter's price where fewer than five homes sold, so a small market has gaps; the
    latest price it did publish in the past year stands in, with the quarter it is from (columns ``price_per_m2``,
    ``year``, ``quarter``; indexed by area code). Nothing older is taken: prices move too much over two years.
    """
    rows = fact[(fact.property_code == property_code) & fact.price_per_m2.notna()]
    order = rows.year * 4 + rows.quarter
    rows = rows[(order <= year * 4 + quarter) & (order > year * 4 + quarter - quarters)]
    newest = rows.assign(order=order).sort_values("order").groupby("area_code").tail(1)
    return newest.set_index("area_code")[["price_per_m2", "year", "quarter"]]


def latest_of(latest_by_type: dict[str, pd.DataFrame], code: str) -> pd.DataFrame:
    """Every area's latest figures for a property type; for all types, the type cheapest per m² there.

    Parameters
    ----------
    latest_by_type : dict
        Property code -> its latest figures, indexed by area code.
    code : str
        A property code, or ``housing.ALL_TYPES``. All types adds the column ``kind``, the code
        of the type taken. An average would move with the mix of sales, so none is made.
    """
    if code != housing.ALL_TYPES:
        return latest_by_type[code]
    rows = pd.concat([frame.assign(kind=kind) for kind, frame in latest_by_type.items()])
    ordered = rows.sort_values("price_per_m2", kind="stable", na_position="last")
    first = ordered[~ordered.index.duplicated()]
    return first.reindex(next(iter(latest_by_type.values())).index)


def dim_areas(price_text: str, nuts: str) -> pd.DataFrame:
    """Every area in the price table with its level and group."""
    frame = pd.read_csv(pd.io.common.StringIO(nuts.lstrip("﻿")), sep=";", dtype={"CODE": str})
    province_of, province = {}, None
    for row in frame.itertuples():
        if row.LEVEL == 2:
            province = row.CODE
        elif row.LEVEL == 3:
            province_of[row.CODE] = province
    rows = []
    for code, name in names(price_text).items():
        code = "000" if code == "00" else code
        if code in housing.AREAS:
            name, group = housing.AREAS[code]
            level = "country" if code == "000" else "region" if len(code) == 3 else "province"
            province = code if level == "province" else ""
        else:
            province = province_of[code]
            name = OWN_NAMES.get(code, name)
            level, group = "municipality", PROVINCE_GROUPS[province]
        rows.append((code, name, group, level, province))
    columns = ["area_code", "area_name", "area_group", "level", "province_code"]
    return pd.DataFrame(rows, columns=columns)


KINDS = ("1", "2", "3", "4", "5")  # Statistics Denmark's municipality groups: capital, metropolitan, provincial, commuter, rural


def with_kinds(towns: pd.DataFrame, groups: pd.DataFrame) -> pd.DataFrame:
    """Each municipality with its Statistics Denmark group (``dst_group``); empty for regions and the country.

    Refused unless every municipality has exactly one of the five groups and no group names an unknown area: a
    classification that has drifted from the municipalities would colour the map wrongly without any sign.
    """
    import checks
    municipalities = set(towns.area_code[towns.level == "municipality"])
    if groups.area_code.duplicated().any():
        raise checks.Refused("municipality_groups.csv names a municipality twice")
    found = dict(zip(groups.area_code, groups.dst_group))
    if set(found) != municipalities:
        raise checks.Refused(f"municipality groups and municipalities differ: {sorted(set(found) ^ municipalities)}")
    if set(found.values()) != set(KINDS):
        raise checks.Refused(f"municipality groups are not the five of Statistics Denmark: {sorted(set(found.values()))}")
    return towns.assign(dst_group=[found.get(code, "") for code in towns.area_code])


def load_areas() -> pd.DataFrame:
    return pd.read_csv(housing.GOLD / "dim_municipality.csv", dtype=str)


def load() -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """Read the committed fact table, area table and release date."""
    fact = pd.read_csv(
        housing.GOLD / "fact_square_metre_prices.csv",
        dtype={"area_code": str, "property_code": str},
    )
    sources = json.loads((housing.GOLD / "sources.json").read_text(encoding="utf-8"))
    return fact, load_areas(), sources["finans_danmark_released"]
