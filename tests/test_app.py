"""The page draws for every area and property type from the committed files."""

import pytest
from streamlit.testing.v1 import AppTest

import housing
import market


def index_view():
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    return app.radio(key="view").set_value("Official index by area").run()


@pytest.mark.parametrize("property_code", list(housing.PROPERTY_TYPES))
def test_every_area_draws(property_code):
    app = index_view()
    app.selectbox(key="property").set_value(property_code).run()
    for area in housing.AREAS:
        app.selectbox(key="area").set_value(area).run()
        assert not app.exception, (area, property_code)


def test_a_series_that_is_not_published_says_so_and_shows_a_dash():
    app = index_view()
    app.selectbox(key="property").set_value("2103")
    app.selectbox(key="area").set_value("04").run()
    assert any("publishes no" in note.value for note in app.info)
    assert any("—" in block.value for block in app.markdown)


def price_column(table):
    rows = [line for line in table.splitlines() if line.startswith("| ")][1:]
    return [row.split("|")[2].strip(" *") for row in rows]


@pytest.mark.parametrize("property_code", list(market.PROPERTY_TYPES))
def test_every_municipality_draws(property_code):
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.selectbox(key="muni_property").set_value(property_code).run()
    app.toggle(key="muni_since").set_value(True).run()
    app.selectbox(key="muni_compare").set_value("147").run()
    for area in market.load_areas().area_code:
        if area == "147":
            continue
        app.selectbox(key="muni").set_value(area).run()
        assert not app.exception, (area, property_code)


def test_the_page_opens_on_copenhagen_with_the_published_figures():
    fact, _, _ = market.load()
    row = market.latest(fact, "0111").set_index("area_code").loc["101"]
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    assert [m.value for m in app.metric][0] == f"{row.price_per_m2:,.0f}"
    assert app.metric[0].delta == f"{row.change_1y:+.1f}% in a year"
    table = next(b.value for b in app.markdown if "| Municipality |" in b.value)
    assert len(price_column(table)) == 28  # the municipalities of Greater Copenhagen


def test_a_missing_square_metre_price_shows_a_dash_never_zero():
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.radio(key="muni_group").set_value("All municipalities").run()
    table = next(b.value for b in app.markdown if "| Municipality |" in b.value)
    prices = price_column(table)
    assert len(prices) == 46
    assert "—" in prices and "0" not in prices
