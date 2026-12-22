"""Figures that must be the publisher's own, or divided by the residents of the same day (22 Dec 2026 audit)."""
import io
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def _bronze(name: str) -> pd.DataFrame:
    text = (ROOT / "data/bronze" / name).read_text(encoding="utf-8").lstrip("\ufeff")
    frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
    return frame.assign(value=pd.to_numeric(frame.INDHOLD, errors="coerce"))


def _gold(indicator: str, gold: Path = ROOT / "data/gold/fact_area_indicators.csv") -> pd.Series:
    facts = pd.read_csv(gold, dtype={"area_code": str})
    return facts[facts.indicator == indicator].set_index("area_code").value


def forest_gaps(gold: Path = ROOT / "data/gold/fact_area_indicators.csv") -> pd.Series:
    """Shown forest share minus Statistics Denmark's own share of the area (AREALDK2, unit 8140)."""
    land = _bronze("arealdk2.csv")
    published = land[(land.ENHED == "8140") & (land.ARE1 == "E")].set_index("OMRÅDE").value
    shown = _gold("forest", gold)
    return (shown.reindex(published.index) - published).dropna()


def car_gaps(gold: Path = ROOT / "data/gold/fact_area_indicators.csv") -> pd.Series:
    """Shown cars per 1,000 minus household cars on 1 January over the residents on 1 January."""
    cars = _bronze("bil710.csv")
    cars = cars[cars.DRIV == "20200"].set_index("OMRÅDE").value
    people = _bronze("folk1a_quarters.csv")
    january = people[people.TID == _bronze("bil710.csv").TID.max() + "K1"]
    expected = cars / january.set_index("OMRÅDE").value * 1000
    return (_gold("car_density", gold).reindex(expected.index) - expected).dropna()


def test_forest_is_the_publishers_own_share():
    gaps = forest_gaps()
    assert len(gaps) >= 98 and gaps.abs().max() < 1e-6


def test_cars_are_divided_by_the_residents_of_the_same_day():
    gaps = car_gaps()
    assert len(gaps) >= 98 and gaps.abs().max() < 0.01
