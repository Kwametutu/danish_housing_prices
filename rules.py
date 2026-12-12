"""The figures set by law that the calculators use.

These are not data: no table publishes them, so they are read by hand from the law and
the Ministry of Taxation's rate tables. Each was checked in the original on ``CHECKED``.
They hold for the years up to ``LAST_YEAR``; after that the page says they may be out of
date. To update: read the sources below again, change the figures and the two dates, and
the tests in ``tests/test_rules.py``.
"""

import datetime as dt

from i18n import mark

CHECKED = "11 December 2026"
LAST_YEAR = 2027

# Property taxes: both are charged on 80% of the public valuation of the year before.
TAXABLE_SHARE = 0.80
VALUE_TAX_LOW, VALUE_TAX_HIGH = 5.1, 14.0  # per 1,000 of the taxable amount
VALUE_TAX_THRESHOLD = 9_007_000  # taxable amount above which the higher rate applies

# Registration fees: (fixed DKK, share of the amount)
DEED_FEE = (1_850, 0.006)
MORTGAGE_FEE = (1_825, 0.0125)

# Borrowing
MIN_DOWN_PAYMENT = 5  # % of the price, the usual starting point
LOAN_LIMIT = {"0111": 80, "2103": 80, "0801": 75}  # % of value a mortgage-credit loan may cover
MAX_YEARS = 30
HIGH_DEBT = 4  # total debt, times yearly income before tax

# Buying
WITHDRAWAL_DAYS = 6  # working days
WITHDRAWAL_FEE = 0.01  # of the price

_RATES = "https://svmn.dk/tal-og-metode/satser/satser-og-beloebsgraenser-i-lovgivningen/"
# What it covers -> (name of the source, address)
SOURCES = {
    mark("Property value tax and land tax"): (
        mark("Ministry of Taxation, rates under the property tax act"), _RATES + "ejendomsskatteloven"),
    mark("Registration fees"): (
        mark("Ministry of Taxation, rates under the registration fee act"), _RATES + "tinglysningsafgiftsloven"),
    mark("Tax rebate for owners who bought before 2024"): (
        mark("Danish Tax Agency"), "https://info.skat.dk/data.aspx?oid=2395699"),
    mark("Mortgage limits and term"): (
        mark("Mortgage-credit act, sections 3 and 5"), "https://www.retsinformation.dk/eli/lta/2025/1541"),
    mark("Down payment and high debt"): (
        mark("Danish Financial Supervisory Authority, guidance"),
        "https://www.retsinformation.dk/api/pdf/237994"),
    mark("Reports, insurance and the right to withdraw"): (
        mark("Act on consumer protection when buying property"),
        "https://www.retsinformation.dk/eli/lta/2015/1123"),
}


def value_tax(valuation: float) -> float:
    """Property value tax a year on a home publicly valued at ``valuation``."""
    base = valuation * TAXABLE_SHARE
    low = min(base, VALUE_TAX_THRESHOLD) * VALUE_TAX_LOW
    high = max(base - VALUE_TAX_THRESHOLD, 0) * VALUE_TAX_HIGH
    return (low + high) / 1000


def land_tax(land_value: float, rate: float) -> float:
    """Land tax a year at a municipality's ``rate`` per 1,000."""
    return land_value * TAXABLE_SHARE * rate / 1000


def deed_fee(price: float) -> float:
    """The fee for registering that the home is now yours."""
    fixed, share = DEED_FEE
    return fixed + share * price


def mortgage_fee(loan: float) -> float:
    """The fee for registering a loan secured on the home."""
    if loan <= 0:
        return 0
    fixed, share = MORTGAGE_FEE
    return fixed + share * loan


def out_of_date(today: dt.date) -> bool:
    return today.year > LAST_YEAR
