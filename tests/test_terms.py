"""Two figures side by side are written one inside brackets, and a change of nothing has no sign."""

import json
import re

from streamlit.testing.v1 import AppTest

import by_postcode
import housing
import views
from test_app import go, open_app

SIGNED_ZERO = re.compile(r"(?<![\d.])[+\-−]0(?:\.0+)?%")


def test_a_change_that_rounds_to_nothing_has_no_sign():
    assert housing.signed(-0.3) == "0%"
    assert housing.signed(0.2) == "0%"
    assert housing.signed(-4.0) == "-4%"
    assert housing.signed(3.4, 1) == "+3.4%"
    assert housing.fmt(-0.04, "{:+.1f}%") == "0.0%"
    assert housing.fmt(-0.4, "{:,.0f}") == "0"
    assert housing.fmt(-0.5, "{:+.1f}") == "-0.5"
    assert housing.fmt(105.0, "{:+.0f}") == "+105"
    assert housing.fmt(float("nan"), "{:+.0f}%") == "—"


def test_the_change_beside_a_postcode_bar_is_in_brackets():
    assert by_postcode.bar_text(14413, -0.3, False) == "14,413 (0%)"
    assert by_postcode.bar_text(10811, -4.0, False) == "10,811 (-4%)"
    assert by_postcode.bar_text(14413, float("nan"), False) == "14,413"
    assert by_postcode.bar_text(77039, 5.0, True) == "77,039 †"


def test_an_area_is_named_with_its_group_in_brackets():
    data = views.load(views.data_version())
    labels = [views.option(data, code) for code in data.codes]
    assert len(set(labels)) == len(labels), "two areas would share one name in the list"
    assert "Aalborg (North Jutland) · 851" in labels
    assert "Bornholm (municipality) · 400" in labels
    # A municipality's number follows its name, so that the list can be searched by number; wider areas have none.
    assert [label for label in labels if "·" in label] == [
        views.option(data, code) for code in data.codes if data.levels[code] == "municipality"]


def test_a_link_shared_before_the_brackets_still_opens_its_area():
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["area"] = "Odense · Funen"
    app.query_params["view"] = "Taxes"
    app.run()
    assert not app.exception
    assert app.selectbox(key="area").value == "461"


def test_no_page_or_chart_shows_a_change_of_minus_or_plus_zero():
    app = open_app()
    for code in ("461", "851"):
        for view in views.VIEWS:
            app.session_state["area"] = code
            go(app, view)
            seen = [m.value for m in app.markdown] + [str(m.delta) for m in app.metric]
            for chart in app.get("plotly_chart"):
                for trace in json.loads(chart.proto.spec).get("data", []):
                    seen += [str(t) for t in trace.get("text") or [] if isinstance(t, (str, int, float))]
            bad = [line for line in seen if SIGNED_ZERO.search(line)]
            assert not bad, (view, code, bad[:3])


def test_a_link_made_before_the_number_was_added_still_opens_the_area():
    from streamlit.testing.v1 import AppTest
    data = views.load(views.data_version())
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params.update({"area": views.bare_option(data, "851")})
    app.run()
    assert not app.exception
    assert app.selectbox(key="area").value == "851"


def test_the_list_can_be_searched_by_municipality_number():
    data = views.load(views.data_version())
    assert "· 101" in views.option(data, "101") and "· 851" in views.option(data, "851")


def test_places_are_many_to_one_and_open_the_municipality_they_lie_in():
    data = views.load(views.data_version())
    entries = views.place_entries(data)
    assert len(entries) == len(data.places)
    lies = {(place, kind, postcode): code for place, kind, postcode, code in entries.values()}
    assert lies[("Brønshøj", "parish", "")] == "101"          # Copenhagen
    assert lies[("Brønshøj", "postcode", "2700")] == "101"
    assert lies[("Hvidovre", "postcode", "2650")] == "167"
    # Many places, one municipality: Copenhagen holds well over a hundred.
    assert sum(code == "101" for *_, code in entries.values()) > 100
    assert all(code in data.codes for *_, code in entries.values())
    assert views.place_label(data, ("Brønshøj", "postcode", "2700", "101"), False) == "2700 Brønshøj (postcode) → Copenhagen"


def test_picking_a_place_in_the_area_list_opens_its_municipality():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.run()
    data = views.load(views.data_version())
    key = next(k for k, e in views.place_entries(data).items() if e[:3] == ("Brønshøj", "parish", ""))
    app.selectbox(key="area").select(key).run()
    assert not app.exception
    assert app.selectbox(key="area").value == "101"
