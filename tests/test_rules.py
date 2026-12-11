"""The sums set by law, each against an answer worked by hand from the rule."""

import datetime as dt

import pytest

import rules


def test_property_value_tax_is_on_eighty_per_cent_of_the_valuation():
    # 80% of 3,000,000 is 2,400,000; 5.1 per 1,000 of that is 12,240.
    assert rules.value_tax(3_000_000) == pytest.approx(12_240)


def test_only_the_part_above_the_threshold_pays_the_higher_rate():
    # Taxable 12,000,000: 9,007,000 at 5.1 (45,935.70) and 2,993,000 at 14 (41,902).
    assert rules.value_tax(15_000_000) == pytest.approx(87_837.70)


def test_land_tax_is_the_municipal_rate_on_eighty_per_cent_of_the_land_value():
    assert rules.land_tax(1_000_000, 5.1) == pytest.approx(4_080)


def test_registration_fees():
    assert rules.deed_fee(3_000_000) == pytest.approx(19_850)
    assert rules.mortgage_fee(2_850_000) == pytest.approx(37_450)
    assert rules.mortgage_fee(0) == 0  # nothing borrowed, nothing to register


def test_a_holiday_home_can_be_mortgaged_less():
    assert rules.LOAN_LIMIT["0111"] == 80 and rules.LOAN_LIMIT["0801"] == 75


def test_the_page_knows_when_its_rules_may_be_out_of_date():
    assert not rules.out_of_date(dt.date(2027, 12, 31))
    assert rules.out_of_date(dt.date(2028, 1, 1))
