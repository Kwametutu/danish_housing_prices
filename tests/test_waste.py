"""The stability gate for household-waste figures by municipality, with faults planted.

Gate, written before the build (proposal of 16 December 2026, section 4): after pooling three years,
at least 90 of 97 municipalities must change by 25% or less from one pooled period to the next on
each waste measure, and every kg-per-resident value must lie between the 1st and 99th percentile of
the five municipality-group values. Until it passes, only the five groups are shown.
"""

import numpy as np
import pandas as pd
import pytest

import waste

YEARS = list(range(2013, 2024))
TOWNS = [str(100 + n) for n in range(97)]
GROUPS = ["1", "2", "3", "4", "5"]


def wide(level=500.0, spread=0.0, shock=None):
    """Area by year: the same figure every year (``spread`` differs by municipality), with a ``shock``
    {area: factor} applied to the latest three years."""
    rows = {}
    for n, code in enumerate(TOWNS):
        rows[code] = [level * (1.02 + spread * n / 97)] * len(YEARS)
    for g, code in enumerate(GROUPS):
        rows[code] = [level * (1 + 0.02 * g)] * len(YEARS)
    frame = pd.DataFrame(rows, index=YEARS).T
    for code, factor in (shock or {}).items():
        frame.loc[code, [2021, 2022, 2023]] *= factor
    return frame


def test_the_pooled_periods_are_the_latest_three_years_back_to_back():
    assert waste.pooled_periods(YEARS) == [[2015, 2016, 2017], [2018, 2019, 2020], [2021, 2022, 2023]]


def test_a_pooled_figure_is_the_mean_and_is_missing_if_any_year_is():
    frame = pd.DataFrame({2021: [1.0, 2.0], 2022: [2.0, np.nan], 2023: [3.0, 3.0]}, index=["a", "b"])
    pooled = waste.pool(frame, [2021, 2022, 2023])
    assert pooled["a"] == 2.0 and np.isnan(pooled["b"])


def test_a_pooled_share_weights_each_year_by_its_tonnes():
    shares = pd.DataFrame({2022: [10.0], 2023: [50.0]}, index=["a"])
    tonnes = pd.DataFrame({2022: [900.0], 2023: [100.0]}, index=["a"])
    assert waste.pool(shares, [2022, 2023], tonnes)["a"] == pytest.approx(14.0)  # not 30


def test_the_number_of_municipalities_that_must_be_stable_scales_90_of_97():
    assert waste.needed(97) == 90 and waste.needed(98) == 91 and waste.needed(50) == 47


def test_a_steady_measure_passes_every_test():
    table = waste.gate({"waste_kg": wide(spread=0.05)}, TOWNS, GROUPS)
    assert waste.passed(table)
    assert set(table.test) == {"change", "band"}
    assert (table[table.test == "change"].within == 97).all()


def test_a_measure_whose_municipalities_move_too_much_fails_the_change_test():
    shock = {code: 1.5 for code in TOWNS[:8]}  # 8 of 97 move by 50%: 89 are stable, 90 are needed
    table = waste.gate({"waste_kg": wide(shock=shock)}, TOWNS, GROUPS)
    change = table[(table.test == "change") & (table.measure == "waste_kg")]
    assert (change.within == 89).any()
    assert not waste.passed(table)


def test_exactly_90_stable_municipalities_pass():
    shock = {code: 1.5 for code in TOWNS[:7]}
    table = waste.gate({"recycling": wide(shock=shock)}, TOWNS, GROUPS)
    assert table[table.test == "change"].passed.all()


def test_a_kg_value_outside_the_group_band_fails_the_band_test():
    frame = wide(spread=0.05)
    frame.loc[TOWNS[3], [2021, 2022, 2023]] = 1500.0  # one municipality far above the five groups
    table = waste.gate({"waste_kg": frame}, TOWNS, GROUPS)
    band = table[table.test == "band"].iloc[0]
    assert band.within == 96 and not band.passed
    assert not waste.passed(table)


def test_the_band_is_the_1st_to_99th_percentile_of_the_five_group_values():
    low, high = waste.band(pd.Series([400.0, 450.0, 500.0, 550.0, 600.0]))
    assert low == pytest.approx(np.percentile([400, 450, 500, 550, 600], 1))
    assert high == pytest.approx(np.percentile([400, 450, 500, 550, 600], 99))


def test_only_kg_per_resident_has_a_band():
    table = waste.gate({"recycling": wide(), "waste_kg": wide()}, TOWNS, GROUPS)
    assert set(table[table.test == "band"].measure) == {"waste_kg"}


def test_a_gate_with_nothing_to_test_does_not_pass():
    assert not waste.passed(waste.gate({}, TOWNS, GROUPS))


def raw_tables(wobble=0.0):
    """Statistics Denmark's two answers for the country, five groups and the 97 towns, 2013-2023.

    Every area has the same figures each year, except that ``wobble`` doubles the latest three
    years for eight towns, enough to fail the change test.
    """
    areas = ["000", *GROUPS, *TOWNS]
    kg = ["KOMGRP;BNØGLE;TID;INDHOLD"]
    tonnes = ["KOMGRP;BEHANDLING;AFFFRAK;TID;INDHOLD"]
    for code in areas:
        for year in YEARS:
            factor = 1 + wobble if code in TOWNS[:8] and year >= 2021 else 1
            kg.append(f"{code};AFFALDIND;{year};{500 * factor:g}")
            for treatment, waste_kind, tons in [("TOT", "TOTHHAFFALD", 1000), ("GENANV", "TOTHHAFFALD", 400),
                                                ("FORBRND", "TOTHHAFFALD", 600), ("TOT", "A", 300),
                                                ("GENANV", "A", 20), ("FORBRND", "A", 280)]:
                tonnes.append(f"{code};{treatment};{waste_kind};{year};{tons}")
    return {"laby25.csv": "\n".join(kg), "laby24.csv": "\n".join(tonnes)}


def test_a_passing_gate_publishes_the_municipalities():
    fact, table = waste.build(raw_tables(), TOWNS)
    assert waste.passed(table)
    assert set(fact.area_code) == {"000", *GROUPS, *TOWNS}


def test_a_failing_gate_publishes_only_the_country_and_the_groups():
    fact, table = waste.build(raw_tables(wobble=1.0), TOWNS)
    assert not waste.passed(table)
    assert set(fact.area_code) == {"000", *GROUPS}
    assert set(fact.measure) == set(waste.MEASURES)
