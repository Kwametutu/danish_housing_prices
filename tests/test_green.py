"""The forest, heath, lake and beach layers and the shares built from them."""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SHARES = ROOT / "data" / "reference" / "green_shares.csv"


def test_every_municipality_has_a_green_file_and_a_row_of_shares():
    shares = pd.read_csv(SHARES)
    outlines = json.loads((ROOT / "data" / "geo" / "municipalities.geojson").read_text())
    codes = {str(f["properties"].get("code") or f["id"]) for f in outlines["features"]}
    files = {p.stem for p in (ROOT / "data" / "geo" / "green").glob("*.json")}
    assert len(shares) == len(files) == 98 and shares.area_code.is_unique
    assert set(shares.area_code.astype(str)) == files
    assert not shares.isna().any().any()


def test_green_shares_are_shares_and_the_known_places_come_out_right():
    shares = pd.read_csv(SHARES).set_index("area_code")
    assert shares[["forest", "heath", "lake"]].ge(0).all().all()
    assert shares[["forest", "heath", "lake"]].sum(axis=1).le(100).all() and shares.beach_km.ge(0).all()
    assert 8 <= shares.forest.median() <= 18, "Danish forest cover is about 14% of the land"
    assert shares.loc[825, "heath"] > 15, "Læsø is mostly heath"
    assert shares.loc[147, "forest"] == 0, "Frederiksberg is a city with no forest"
    assert shares.loc[787, "beach_km"] > 50, "Thisted has the long North Sea coast"
