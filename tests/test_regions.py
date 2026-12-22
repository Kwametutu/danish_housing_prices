"""Long lists of municipalities are shown one part of the country at a time (regions.py)."""
import housing
import regions
from test_app import go, load, open_app


def listed(app, column):
    return next(d.value for d in app.dataframe if column in d.value.columns)


def test_every_municipality_belongs_to_one_part_that_the_lists_offer():
    data = load()
    assert len(data.towns) == 98
    assert {data.groups[c] for c in data.towns} <= set(housing.GROUPS.values())
    assert sum(len([c for c in data.towns if regions.part_of(data, c) == k]) for k in housing.GROUPS) == 98


def test_a_pick_is_kept_from_page_to_page_and_places_stay_national():
    app = open_app()
    app.selectbox(key="area").set_value("461").run()  # Odense, on Funen
    go(app, "nature")
    funen = listed(app, "Flood, %")
    assert "Odense" in set(funen["Municipality"]) and len(funen) < 30
    app.session_state[regions.HELD] = ["north-jutland"]
    app.run()
    north = listed(app, "Flood, %")
    assert "Odense" not in set(north["Municipality"]) and "Aalborg" in set(north["Municipality"])
    assert north["Rank"].max() > len(north)  # a place among all 98, not within the region
    go(app, "transport")
    assert not app.exception
    trains = listed(app, "Stations")
    assert "Aalborg" in set(trains["Municipality"]) and len(trains) == len(north)


def test_bornholm_is_a_part_of_the_country_one_can_pick():
    assert "Bornholm" in housing.GROUPS.values()


def test_reset_takes_the_list_back_to_the_areas_own_part_of_the_country():
    """Reset left a reader's pick in place: Funen stayed listed after "Reset all choices" (audit, 22 December 2026)."""
    app = open_app()
    app.selectbox(key="area").set_value("461").run()  # Odense, on Funen
    go(app, "nature")
    app.session_state[regions.HELD] = ["north-jutland"]
    app.run()
    assert "Aalborg" in set(listed(app, "Flood, %")["Municipality"])
    next(b for b in app.button if b.label == "Reset all choices").click().run()
    go(app, "nature")
    names = set(listed(app, "Flood, %")["Municipality"])
    assert "Aalborg" not in names
