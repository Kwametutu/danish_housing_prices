"""A municipality whose newest quarter has no published price shows its latest price from the past year, marked.

Finans Danmark withholds a quarter's price where fewer than five homes sold, so the flats map was grey for 36 of
98 municipalities in 2026 Q3; 13 of them had a published flat price earlier that year (Albert, 22 Dec 2026)."""
import json

import pandas as pd

import finder
import housing
import market
import views
from test_app import open_app


def _expected(data, kind):
    m2 = data.m2[(data.m2.property_code == kind) & data.m2.area_code.isin(data.towns)].copy()
    m2["t"] = m2.year * 4 + m2.quarter
    newest = int(m2.t.max())
    published = m2[m2.price_per_m2.notna() & (m2.t > newest - 4)].sort_values("t").groupby("area_code").tail(1)
    return newest, published.set_index("area_code")


def test_a_missing_newest_price_is_filled_from_the_past_year_and_marked():
    data = views.load(views.data_version())
    for kind in housing.PROPERTY_TYPES:
        newest, published = _expected(data, kind)
        frame = finder.table(data, kind, 100)
        now = market.latest_of(data.latest, kind).price_per_m2.reindex(data.towns)
        filled = frame.index[now.isna() & frame.price.notna()]
        for code in frame.index:
            if pd.notna(now.get(code)):
                assert frame.at[code, "price"] == now[code] and pd.isna(frame.at[code, "price_from"])
            elif code in published.index:
                row = published.loc[code]
                assert frame.at[code, "price"] == row.price_per_m2
                assert frame.at[code, "price_from"] and str(int(row.year)) in frame.at[code, "price_from"]
                assert pd.isna(frame.at[code, "change"])  # a change in a year belongs to the newest quarter only
            else:
                assert pd.isna(frame.at[code, "price"])  # nothing published in the past year stays missing
        if kind == "2103":
            assert len(filled) > 0


def test_the_map_and_the_page_say_which_prices_are_older():
    app = open_app("find")
    app.session_state["type"] = "2103"
    app.run()
    assert not app.exception
    shown = "\n".join(c.value for c in app.caption)
    assert "from an earlier quarter of the past year" in shown
    spec = " ".join(c.proto.spec for c in app.get("plotly_chart"))
    assert "from 20" in spec
