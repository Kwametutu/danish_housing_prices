"""The Getting around page: the file holds a plausible network, every station sits in a municipality, the page counts them."""

import json

import pandas as pd

import transport
from test_app import go, load, open_app


def held():
    return transport.load(transport.FILE.stat().st_mtime_ns)


def test_the_network_file_has_each_kind_of_station_and_line_and_credits_openstreetmap():
    data = held()
    stations = data["stations"]
    assert set(stations["mode"]) == set(transport.MODES)
    assert set(transport.MODES) == set(data["lines"]) and all(data["lines"][k] for k in data["lines"])
    assert "OpenStreetMap" in data["source"] and "ODbL" in data["source"]
    assert 400 <= len(stations) <= 1500  # the country has some six hundred stations; far off means a broken read


def test_known_places_are_where_a_reader_would_look_for_them():
    stations = held()["stations"]
    towns = load().towns
    assert set(stations.area) <= set(towns)  # every station sits in a municipality of the dashboard
    metro = stations[stations["mode"] == "metro"]
    assert {"101", "147"} <= set(metro.area)  # Copenhagen and Frederiksberg have the metro
    assert (stations[stations.area == "751"]["mode"] == "light").any()  # Aarhus has its light rail
    assert not (stations[stations.area == "400"]).shape[0]  # Bornholm has no railway
    assert stations.lat.between(54.5, 57.8).all() and stations.lon.between(8.0, 15.3).all()


def test_the_counts_add_up_and_a_municipality_without_a_station_is_a_zero():
    data = load()
    counted = transport.counts(held()["stations"], data.towns)
    assert list(counted.index) == data.towns
    # a station served by several kinds of train is one station, counted once under each kind (22 Dec 2026)
    assert (counted[list(transport.MODES)].sum(axis=1) >= counted.stations).all()
    assert counted.stations.sum() == len(held()["stations"].drop_duplicates(["area", "name"]))
    assert (counted.change <= counted.stations).all() and counted.loc["400", "stations"] == 0


def test_the_page_draws_a_map_a_sortable_table_and_the_chosen_municipality_in_words():
    app = open_app()
    app.selectbox(key="area").set_value("751").run()
    go(app, "transport")
    assert not app.exception
    assert any("Aarhus" in m.value and "stations" in m.value for m in app.markdown)
    frame = max(app.dataframe, key=lambda d: len(d.value)).value
    # Aarhus's part of the country first; numbers stay numbers, so a click sorts them
    assert "Aarhus" in set(frame["Municipality"]) and 5 < len(frame) < 30
    assert frame.select_dtypes("number").shape[1] >= 5
    app.session_state["listed_held"] = []
    app.run()
    assert len(max(app.dataframe, key=lambda d: len(d.value)).value) == 98
    assert json.loads(app.get("plotly_chart")[0].proto.spec)["data"]


def test_a_municipality_without_stations_says_so_instead_of_showing_zero_cards_alone():
    app = open_app()
    app.selectbox(key="area").set_value("400").run()
    go(app, "transport")
    assert not app.exception
    assert any("no railway" in i.value for i in app.info)


def test_places_to_change_follow_the_kinds_that_are_shown():
    stations = held()["stations"]
    both = transport.places_to_change(stations[stations["mode"].isin(["rail", "metro"])])
    only_rail = transport.places_to_change(stations[stations["mode"] == "rail"])
    assert len(only_rail) == 0 and len(both) > 0  # one kind alone has nothing to change to
    assert set(both["mode"]) <= {"rail", "metro"}
    near = pd.DataFrame({"lon": [10.0, 10.001, 12.0], "lat": [55.0, 55.001, 56.0], "mode": ["rail", "metro", "rail"]})
    assert list(transport.places_to_change(near).index) == [0, 1]  # a station alone is not a place to change


def test_the_main_cities_lie_in_denmark_and_each_has_a_danish_name():
    assert len(transport.CITIES) >= 25
    assert all(54.5 < lat < 57.8 and 8.0 < lon < 15.3 for _, _, lon, lat in transport.CITIES)
    assert len({english for english, *_ in transport.CITIES}) == len(transport.CITIES)


def test_the_kinds_can_be_switched_off_and_the_page_still_draws():
    app = open_app()
    go(app, "transport")
    app.pills(key="transport_modes").set_value(["metro"]).run()
    assert not app.exception
    app.pills(key="transport_modes").set_value([]).run()
    assert not app.exception
    assert any("Pick at least one kind" in i.value for i in app.info)


def _view_box(centre, zoom, width, height):
    """The longitudes and latitudes a web map of this size shows at this centre and zoom."""
    import math
    world = 512 * 2 ** zoom  # pixels around the world
    west = centre["lon"] - 360 * (width / 2) / world
    east = centre["lon"] + 360 * (width / 2) / world
    y = math.log(math.tan(math.pi / 4 + math.radians(centre["lat"]) / 2))
    top, bottom = y + 2 * math.pi * (height / 2) / world, y - 2 * math.pi * (height / 2) / world
    lat = lambda v: math.degrees(2 * math.atan(math.exp(v)) - math.pi / 2)
    return west, lat(bottom), east, lat(top)


def test_a_map_never_cuts_off_the_tip_of_denmark_or_bornholm_at_any_width():
    import nature
    west, south, east, north = transport.COUNTRY
    for width in (340, 640, 700, 900):
        centre, zoom = nature.fit_view(*transport.COUNTRY, width, 760, margin=0.03)
        w, s, e, n = _view_box(centre, zoom, width, 760)
        assert w <= west and s <= south and e >= east and n >= north, width
    assert north >= 57.75 and east >= 15.1  # Skagen and Bornholm are inside the box that is fitted


def test_the_map_of_one_municipality_keeps_it_whole_with_a_margin():
    import nature
    geo = json.loads(nature.OUTLINES.read_text(encoding="utf-8"))
    for feature in geo["features"]:
        lon, lat = zip(*nature._points(feature["geometry"]["coordinates"]))
        centre, zoom = nature.frame_of(feature["geometry"], width=340, height=600)
        w, s, e, n = _view_box(centre, zoom, 340, 600)
        assert w < min(lon) and e > max(lon) and s < min(lat) and n > max(lat), feature["id"]
