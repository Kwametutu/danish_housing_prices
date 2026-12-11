"""Tests for Finans Danmark's square metre prices, sales and time on market."""

import math

import pandas as pd

import market

PX = '''CHARSET="ANSI";
TITLE="Property prices; by area"
"and time";
STUB="prices of completed transactions","property category","area";
HEADING="time";
VALUES("prices of completed transactions")="Transaction price realised";
VALUES("property category")="Detached/terraced house";
VALUES("area")="All Denmark","Frederiksberg";
VALUES("time")="2025Q2","2026Q2";
CODES("prices of completed transactions")="REAL";
CODES("property category")="1";
CODES("area")="00",
"147";
CODES("time")="2025K2","2026K2";
LAST-UPDATED="20260918 08:00";
DATA=
18000 19521
80000 "..";
'''


def test_px_cells_are_read_with_their_codes():
    cells = market.parse_px(PX)
    assert len(cells) == 4
    assert list(cells.columns)[-2:] == ["time", "value"]
    hit = cells[(cells.area == "00") & (cells.time == "2026K2")]
    assert hit.value.tolist() == [19521]
    assert math.isnan(cells[(cells.area == "147") & (cells.time == "2026K2")].value.iloc[0])
    assert market.released(PX) == "2026-09-18"


def _px(values: str) -> str:
    return PX.split("DATA=")[0] + "DATA=\n" + values + ";\n"


def test_shaping_uses_statistics_denmark_codes_and_leaves_gaps_missing():
    fact = market.shape(
        price=[PX], sales=[_px('900 1000 0 10')], days=[_px('90 80 0 0')]
    )
    denmark = fact[(fact.area_code == "000") & (fact.year == 2026)].iloc[0]
    assert (denmark.property_code, denmark.quarter) == ("0111", 2)
    assert (denmark.price_per_m2, denmark.sales, denmark.days_on_market) == (19521, 1000, 80)
    town = fact[(fact.area_code == "147") & (fact.year == 2025)].iloc[0]
    assert town.sales == 0  # none sold is a real zero
    assert pd.isna(town.days_on_market)  # but no sale has no selling time
    sold = fact[(fact.area_code == "147") & (fact.year == 2026)].iloc[0]
    assert sold.sales == 10 and pd.isna(sold.days_on_market)  # 0 days = no figure
    assert fact.preliminary.tolist().count(True) == 2


def test_one_year_change_compares_the_same_quarter():
    fact = market.shape(price=[PX], sales=[_px('1 1 1 1')], days=[_px('1 1 1 1')])
    latest = market.latest(fact, "0111").set_index("area_code")
    assert round(latest.loc["000", "change_1y"], 2) == 8.45
    assert pd.isna(latest.loc["147", "price_per_m2"])
    assert pd.isna(latest.loc["147", "change_1y"])


def test_municipality_groups():
    areas = market.load_areas()
    level = areas.groupby("level").size()
    assert level["municipality"] == 98
    assert (areas.area_group == "Funen").sum() == 11  # ten municipalities and the province
    assert areas.set_index("area_code").loc["461", "area_group"] == "Funen"  # Odense
    assert (areas.area_group == "Greater Copenhagen").sum() - 3 == 28
    assert areas.set_index("area_code").loc["400", "area_group"] == "Bornholm"
    assert areas.set_index("area_code").loc["360", "area_group"] == "Zealand"


def test_committed_market_data_is_complete():
    fact, areas, released = market.load()
    assert set(fact.area_code) == set(areas.area_code)
    assert not fact.duplicated(["area_code", "property_code", "year", "quarter"]).any()
    assert not (fact.price_per_m2 == 0).any()
    assert released >= "2026-09-18"
