"""Prices within a municipality, by postcode.

Finans Danmark's price per square metre (BM011) and homes sold (BM021) by postcode, and
Statistics Denmark's residents by postcode and municipality (POSTNR2), which says where
each postcode lies. Shapes what ``extract.py`` downloads. No network access here.
"""

import io
import math
import re

import pandas as pd

import market
from weather import Bad

# Table -> (set of postcodes, set of property categories, (third variable, set, value))
TABLES = {
    "BM011": ("VM20PNR11", "VM20EJKAT011", ("PRIS20", "VM20PRIS011", "REAL")),
    "BM021": ("VM20PNR021", "VM20EJKAT020", ("BEV20", "VM20BOL020", "SALG")),
}
FILES = [f"{table.lower()}_{category}.px" for table in TABLES for category in market.PROPERTY_CODES]
RESIDENTS_FILE = "postnr2.csv"
RESIDENTS_QUERY = ("POSTNR2", {"PNR20": ["*"], "Tid": ["(1)"]})
WANTED = (1000, 5999)  # the postcodes of Zealand, Funen and Bornholm
QUARTERS = 8  # this year and the year before
KEY = ["postcode", "property_code", "year", "quarter"]
FACT, DIM = "fact_postcode_prices.csv", "dim_postcode.csv"
# A postcode is listed under a municipality that holds this much of it, or when it holds
# this much of the municipality. The first keeps out slivers across a border.
OF_THE_POSTCODE, OF_THE_TOWN = 0.10, 0.05
COVERED = 0.97  # share of residents who must fall in a postcode we have prices for
FEW_SALES = 20  # a change on a year needs this many priced sales on both sides


def _cells(texts: list[str], name: str) -> pd.Series:
    try:
        cells = pd.concat([market.parse_px(text) for text in texts], ignore_index=True)
        period = cells["time"].str.split("K", expand=True).astype(int)
        index = pd.MultiIndex.from_arrays(
            [cells["postal code"], cells["property category"].map(market.PROPERTY_CODES),
             period[0], period[1]], names=KEY)
    except (KeyError, ValueError, IndexError) as error:
        raise Bad(f"the postcode table of {name} cannot be read: {error}") from error
    if index.duplicated().any():
        raise Bad(f"the postcode table of {name} gives a figure twice")
    return pd.Series(cells["value"].to_numpy(), index=index, name=name)


def shape(price: list[str], sales: list[str]) -> pd.DataFrame:
    """One row per postcode, property type and quarter: price per m² and homes sold."""
    prices, sold = _cells(price, "price_per_m2"), _cells(sales, "sales")
    if set(prices.index) != set(sold.index):
        raise Bad("the postcode prices and sales do not cover the same postcodes and quarters")
    fact = pd.concat([prices, sold], axis=1).reset_index()
    fact.loc[fact.price_per_m2 == 0, "price_per_m2"] = math.nan
    order = fact.year * 4 + fact.quarter
    fact["preliminary"] = order > order.max() - 4
    for column in ("price_per_m2", "sales"):
        fact[column] = fact[column].round().astype("Int64")
    return fact.sort_values(KEY, ignore_index=True)


def ranges(price_text: str) -> list[tuple[int, int, str, str]]:
    """Finans Danmark's postcodes: (first, last, code, name). Central Copenhagen is
    published in two ranges, such as 1000-1499."""
    statements = market._statements(price_text)
    codes = market._strings(statements['CODES("postal code")'])
    labels = market._strings(statements['VALUES("postal code")'])
    found = []
    for code, label in zip(codes, labels):
        parts = re.fullmatch(r"(\d{4})(?:-(\d{4}))?\s+(.+)", label.strip())
        if not parts:
            raise Bad(f"a postcode is labelled in a new way: {label}")
        name = parts[3].replace("Kbh.", "København ").strip(". ")
        found.append((int(parts[1]), int(parts[2] or parts[1]), code, name))
    return found


def residents(text: str) -> pd.DataFrame:
    """Residents by municipality and postcode: area_code, pnr, people."""
    frame = pd.read_csv(io.StringIO(text.lstrip("﻿")), sep=";", dtype=str)
    if not {"PNR20", "TID", "INDHOLD"} <= set(frame.columns):
        raise Bad(f"{RESIDENTS_FILE} has lost a column")
    frame = frame[frame.PNR20.str.fullmatch(r"\d{7}")]  # municipality and postcode together
    people = pd.to_numeric(frame.INDHOLD, errors="coerce")
    if people.isna().any() or not len(frame):
        raise Bad(f"{RESIDENTS_FILE} holds values that are not numbers")
    return pd.DataFrame({"area_code": frame.PNR20.str[:3], "pnr": frame.PNR20.str[3:].astype(int),
                         "people": people.astype(int)})


def areas(price_text: str, residents_text: str, towns: set[str]) -> pd.DataFrame:
    """Which postcodes lie in which municipality.

    Returns
    -------
    pandas.DataFrame
        postcode, label, area_code, residents (of that municipality in the postcode) and
        share (of the postcode's residents who live in that municipality).
    """
    listed = ranges(price_text)
    codes = {number: code for first, last, code, _ in listed for number in range(first, last + 1)}
    labels = {
        code: f"{first} {name}" if first == last else f"{first}-{last} {name}"
        for first, last, code, name in listed
    }
    people = residents(residents_text)
    people["postcode"] = people.pnr.map(codes)
    whole = people.groupby("postcode").people.sum()
    here = people[people.area_code.isin(towns)]
    # 9999 marks people with no known address.
    known = here[here.pnr != 9999]
    covered = known.postcode.notna().mul(known.people).sum() / known.people.sum()
    if covered < COVERED:
        raise Bad(f"only {covered:.0%} of residents live in a postcode that has prices")
    pairs = known.dropna(subset=["postcode"]).groupby(["postcode", "area_code"]).people.sum()
    pairs = pairs[pairs > 0].reset_index()
    share = pairs.people / pairs.postcode.map(whole)
    of_town = pairs.people / pairs.area_code.map(pairs.groupby("area_code").people.sum())
    keep = (share >= OF_THE_POSTCODE) | (of_town >= OF_THE_TOWN)
    found = pd.DataFrame({
        "postcode": pairs.postcode[keep],
        "label": pairs.postcode[keep].map(labels),
        "area_code": pairs.area_code[keep],
        "residents": pairs.people[keep],
        "share": share[keep].round(3),
    })
    without = sorted(towns - set(found.area_code))
    if without:
        raise Bad(f"no postcode found for municipality {', '.join(without[:5])}")
    return found.sort_values(["area_code", "postcode"], ignore_index=True)


def check(fact: pd.DataFrame) -> None:
    """Plausible prices, and a newest quarter that is not mostly empty."""
    price = fact.price_per_m2.astype("float64")
    bad = fact[(price < 500) | (price > 300_000)]
    if len(bad):
        raise Bad(f"postcode {bad.postcode.iloc[0]}: price {bad.price_per_m2.iloc[0]} is implausible")
    order = fact.year * 4 + fact.quarter
    priced = fact.price_per_m2.notna().groupby(order).sum()
    usual = priced.iloc[-5:-1].median()
    # A first publication of a quarter holds fewer postcodes than a settled one, about 80%.
    if usual and priced.iloc[-1] < 0.5 * usual:
        raise Bad(f"only {priced.iloc[-1]} postcode prices in the newest quarter, usually {usual:.0f}")


def newest(fact: pd.DataFrame) -> int:
    """The newest quarter as one number, for comparing tables."""
    return int((fact.year * 4 + fact.quarter).max())


def compare(held: pd.DataFrame, fact: pd.DataFrame, held_areas: pd.DataFrame,
            found: pd.DataFrame, accept: bool = False) -> pd.DataFrame:
    """Nothing published may quietly vanish or change a lot; return what changed.

    The table holds a moving window of quarters, so only quarters in both are compared.
    """
    if newest(fact) < newest(held):
        raise Bad("the postcode prices end on an older quarter than what is published")
    if found.postcode.nunique() < 0.95 * held_areas.postcode.nunique() and not accept:
        raise Bad(f"{found.postcode.nunique()} postcodes, down from {held_areas.postcode.nunique()}")
    both = held.merge(fact, on=KEY, how="inner", suffixes=("_old", ""))
    had = both.price_per_m2_old.notna()
    gone = int((had & both.price_per_m2.isna()).sum())
    if gone > 0.05 * max(int(had.sum()), 1) and not accept:
        raise Bad(f"{gone} published postcode prices are now missing")
    old = both.price_per_m2_old.astype("float64")
    new = both.price_per_m2.astype("float64")
    pair = old.notna() & new.notna()
    big = pair & (((new - old) / old).abs() > 0.25)
    if big.sum() > 0.10 * max(int(pair.sum()), 1) and not accept:
        raise Bad(f"{int(big.sum())} postcode prices changed by more than 25%")
    changes = []
    for measure in ("price_per_m2", "sales"):
        before = both[f"{measure}_old"].astype("float64")
        after = both[measure].astype("float64")
        differs = before.notna() & ((before != after) | after.isna())
        changed = both.loc[differs, KEY].rename(columns={"postcode": "area_code"})
        changes.append(changed.assign(table=FACT, measure=measure, old=before[differs],
                                      new=after[differs]))
    return pd.concat(changes, ignore_index=True)


def last_year(fact: pd.DataFrame, property_code: str) -> pd.DataFrame:
    """Each postcode over the latest four quarters, and the change on the four before.

    Finans Danmark publishes a postcode's price only for a quarter with at least five
    sales, so a year's figure is the average of the published quarters, each weighted by
    the homes sold in it. That is our calculation.

    Returns
    -------
    pandas.DataFrame
        Indexed by postcode: price (DKK per m²), sales (homes sold in the year),
        quarters (how many had a price) and change (per cent, missing unless both years
        rest on enough sales).
    """
    chosen = fact[fact.property_code == property_code]
    order = chosen.year * 4 + chosen.quarter
    top = order.max()

    def year(part: pd.DataFrame) -> pd.DataFrame:
        priced = part.dropna(subset=["price_per_m2"])
        weight = priced.sales.astype("float64").clip(lower=5)  # a price rests on five or more
        total = (priced.price_per_m2.astype("float64") * weight).groupby(priced.postcode).sum()
        weights = weight.groupby(priced.postcode).sum()
        return pd.DataFrame({
            "price": total / weights,
            "weight": weights,
            "quarters": priced.groupby("postcode").size(),
        })

    now = year(chosen[order > top - 4])
    before = year(chosen[(order > top - 8) & (order <= top - 4)]).reindex(now.index)
    enough = (now.weight >= FEW_SALES) & (before.weight >= FEW_SALES)
    now["change"] = ((now.price / before.price - 1) * 100).where(enough)
    sold = chosen[order > top - 4].groupby("postcode").sales.sum(min_count=1)
    now["sales"] = sold.reindex(now.index)
    return now[["price", "sales", "quarters", "change"]]
