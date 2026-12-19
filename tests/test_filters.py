"""Several regions at once, and "All types" beside the three property types."""

import re

import pandas as pd
from streamlit.testing.v1 import AppTest

import finder
import housing
import market
from test_app import open_app, text

KINDS = list(housing.PROPERTY_TYPES)


def _matched(app) -> int:
    return int(re.search(r"\*\*(\d+) of \d+ municipalities\*\*", text(app)).group(1))


def test_the_cheapest_type_is_taken_area_by_area_and_a_missing_price_is_never_the_cheapest():
    def table(a, b):
        return pd.DataFrame({"price_per_m2": [a, b]}, index=["x", "y"])

    latest = {"0111": table(20.0, None), "2103": table(30.0, None), "0801": table(None, None)}
    found = market.latest_of(latest, housing.ALL_TYPES)
    assert found.loc["x", "price_per_m2"] == 20.0 and found.loc["x", "kind"] == "0111"
    assert list(found.index) == ["x", "y"] and pd.isna(found.loc["y", "price_per_m2"])
    assert market.latest_of(latest, "2103") is latest["2103"]


def test_two_regions_together_match_what_each_matches_alone():
    app = open_app("find")
    alone = {}
    for region in ("funen", "zealand"):
        app.pills(key="within").set_value([region]).run()
        alone[region] = _matched(app)
    app.pills(key="within").set_value(["funen", "zealand"]).run()
    assert not app.exception and _matched(app) == alone["funen"] + alone["zealand"]
    app.pills(key="within").set_value([]).run()
    assert _matched(app) > alone["funen"] + alone["zealand"]  # none chosen is everywhere


def test_an_address_with_several_regions_and_all_types_opens_as_written():
    frame = pd.DataFrame({"group": ["funen", "zealand", "gc"], "price": [1.0, 2.0, 3.0]})
    keep, _ = finder.matches(frame.assign(home=1.0, commute=1.0, crime=1.0, nature=1.0, sea_flood=0.0),
                             ["funen", "gc"], 15.0, 40, 150, 0)
    assert list(keep) == [True, False, True]
    app = AppTest.from_file("../app.py", default_timeout=90)  # a fresh visit: the address is there before anything runs
    app.query_params["view"] = "Find an area"
    app.query_params["type"] = "All types"
    app.query_params["within"] = ["Funen", "Zealand"]
    app.run()
    assert not app.exception
    assert app.radio(key="type").value == housing.ALL_TYPES
    assert sorted(app.pills(key="within").value) == ["funen", "zealand"]


def test_the_finder_with_all_types_names_the_cheapest_type_and_leaves_out_no_one_a_single_type_keeps():
    app = open_app("find")
    assert app.radio(key="type").value == "0111"  # houses stay the starting choice
    single = []
    for kind in KINDS:
        app.radio(key="type").set_value(kind).run()
        single.append(_matched(app))
    app.radio(key="type").set_value(housing.ALL_TYPES).run()
    assert not app.exception and _matched(app) >= max(single)
    assert any("cheapest type" in c.value for c in app.caption)


def test_all_types_shows_each_type_on_the_price_affordability_and_economy_pages():
    for view in ("price", "afford", "economy"):
        app = open_app(view)
        app.radio(key="type").set_value(housing.ALL_TYPES).run()
        assert not app.exception, view
        seen = text(app) + " ".join(m.label for m in app.metric)
        if view != "economy":
            for name in housing.PROPERTY_TYPES.values():
                assert name in seen, (view, name)
    app = open_app("price")
    app.radio(key="type").set_value(housing.ALL_TYPES).run()
    values = [m.value for m in app.metric][:3]
    for kind, value in zip(KINDS, values):
        app.radio(key="type").set_value(kind).run()
        assert app.metric[0].value == value  # the same published figure, not an average
