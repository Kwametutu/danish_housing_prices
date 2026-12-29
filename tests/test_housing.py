"""Tests for the shaping of Statistics Denmark data and the page that shows it."""

import math

import pandas as pd

import housing

EJ56 = """﻿OMRÅDE;EJENDOMSKATE;TAL;TID;INDHOLD
04;2103;100;2026K2;..
04;2103;310;2026K2;..
000;2103;100;2026K2;128.6
000;2103;310;2026K2;12.2
000;2103;100;2025K2;114.6
000;2103;310;2025K2;4.0
"""
EJEN77 = """﻿OMRÅDE;EJENDOMSKATE;BNØGLE;OVERDRAG;TID;INDHOLD
04;2103;2;1;2026K2;0
04;2103;3;1;2026K2;0
000;2103;2;1;2026K2;9000
000;2103;3;1;2026K2;3000
000;2103;2;1;2025K2;8000
000;2103;3;1;2025K2;2500
"""


def _row(frame, area, year):
    hit = frame[(frame.area_code == area) & (frame.year == year)]
    assert len(hit) == 1
    return hit.iloc[0]


def test_codes_stay_text_and_figures_are_joined():
    fact = housing.shape(EJ56, EJEN77)
    row = _row(fact, "000", 2026)
    assert (row.quarter, row.price_index, row.yoy_change_pct) == (2, 128.6, 12.2)
    assert (row.avg_price_dkk_thousand, row.sales_in_price) == (3000, 9000)
    assert len(fact) == 3


def test_missing_is_never_zero():
    row = _row(housing.shape(EJ56, EJEN77), "04", 2026)
    assert math.isnan(row.price_index)
    assert math.isnan(row.yoy_change_pct)
    assert math.isnan(row.avg_price_dkk_thousand)  # published as 0 with no sales
    assert row.sales_in_price == 0  # a count of none is a real zero


def test_formatting_shows_a_dash_for_a_missing_figure():
    assert housing.fmt(float("nan"), "{:.1f}") == "—"
    assert housing.fmt(None, "{:.1f}") == "—"
    assert housing.fmt(0.0, "{:+.1f}%") == "0%"  # a change of nothing carries no sign and no decimals


def test_rows_are_sorted_so_a_rebuild_is_identical():
    lines = EJ56.splitlines()
    shuffled = "\n".join([lines[0], *reversed(lines[1:])])
    assert housing.shape(shuffled, EJEN77).to_csv() == housing.shape(EJ56, EJEN77).to_csv()


def test_only_the_last_four_quarters_are_preliminary():
    fact = housing.shape(EJ56, EJEN77)
    assert _row(fact, "000", 2026).preliminary
    assert not _row(fact, "000", 2025).preliminary


def test_a_quarter_alone_between_gaps_is_marked():
    nan = float("nan")
    values = pd.Series([1.0, nan, 2.0, nan, 3.0, 4.0])
    assert list(housing.alone(values)) == [True, False, True, False, False, False]


def test_areas_carry_their_municipalities():
    nuts = (
        '﻿SEQUENCE;CODE;LEVEL;TITLE\n1;"085";1;Region Zealand\n'
        '2;"05";2;Province East Zealand\n3;"253";3;Greve\n'
        '4;"06";2;Province West and South Zealand\n5;"360";3;Lolland\n'
    )
    members = housing.municipalities(nuts)
    assert members["06"] == ["Lolland"]
    assert members["085"] == ["Greve", "Lolland"]


def test_committed_data_covers_every_area_and_type():
    fact, areas, _ = housing.load()
    assert set(fact.area_code) == set(housing.AREAS) == set(areas.area_code)
    assert set(fact.property_code) == set(housing.PROPERTY_TYPES)
    assert not fact.duplicated(["area_code", "property_code", "year", "quarter"]).any()
    assert not (fact.avg_price_dkk_thousand == 0).any()
    assert not (fact.price_index == 0).any()
