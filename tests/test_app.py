"""The page draws for every area and property type from the committed files."""

import pytest
from streamlit.testing.v1 import AppTest

import housing


@pytest.mark.parametrize("property_code", list(housing.PROPERTY_TYPES))
def test_every_area_draws(property_code):
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.selectbox(key="property").set_value(property_code).run()
    for area in housing.AREAS:
        app.selectbox(key="area").set_value(area).run()
        assert not app.exception, (area, property_code)


def test_a_series_that_is_not_published_says_so_and_shows_a_dash():
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.selectbox(key="property").set_value("2103")
    app.selectbox(key="area").set_value("04").run()
    assert any("publishes no" in note.value for note in app.info)
    assert any("—" in block.value for block in app.markdown)
