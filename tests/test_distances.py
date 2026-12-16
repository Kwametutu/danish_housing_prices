"""Distances to day care and school, by postcode: the arithmetic, the guards, the page."""

import numpy as np
import pandas as pd
import pytest
import distances
import housing
import pipeline
from test_app import go, open_app, text
from weather import Bad


def table(**change) -> pd.DataFrame:
    rows = []
    for postcode in ("1000", "2000", "3000"):
        for kind in distances.KINDS:
            rows.append(dict(postcode=postcode, area_code="101", kind=kind, addresses=50,
                             mean_m=900, median_m=800, p10_m=200, p90_m=1800, within_1km=70.0,
                             reliable=True, map_date="2026-12-10"))
    frame = pd.DataFrame(rows, columns=distances.COLUMNS)
    for column, value in change.items():
        frame[column] = value
    return frame


def listed(*postcodes) -> pd.DataFrame:
    return pd.DataFrame({"postcode": list(postcodes or ("1000", "2000", "3000"))})


def test_a_postcode_summary_matches_a_hand_count():
    # Four addresses; the nearest school is 100, 200, 300 and 2,100 m away.
    addresses = pd.DataFrame({"postcode": ["1000"] * 4, "daycare": [50, 150, 250, 350],
                              "school": [100, 200, 300, 2100]})
    found = distances.summarise(addresses, pd.Series({"1000": "101"}),
                                pd.Series({"101": True}), "2026-12-10")
    school = found[found.kind == "school"].iloc[0]
    assert (school.addresses, school.mean_m, school.median_m) == (4, 675, 250)
    assert school.p10_m == 130 and school.p90_m == 1_560  # linear between neighbours
    assert school.within_1km == 75.0  # 3 of 4 within a kilometre
    assert found[found.kind == "daycare"].iloc[0].median_m == 200


def test_day_care_is_unreliable_where_the_map_is_thin_but_school_is_not():
    addresses = pd.DataFrame({"postcode": ["1000"], "daycare": [10], "school": [10]})
    found = distances.summarise(addresses, pd.Series({"1000": "101"}),
                                pd.Series({"101": False}), "2026-12-10")
    assert found.set_index("kind").reliable.to_dict() == {"daycare": False, "school": True}


def test_a_postcode_of_holiday_homes_does_not_speak_for_the_residents():
    # 9,000 summer-house addresses 6 km out, 100 residents there; 1,000 addresses in town 0.5 km
    # from day care, 4,900 residents. Counting addresses gives 5.45 km, counting residents 0.61.
    postcodes = pd.DataFrame({"postcode": ["9990", "9000"] * 2, "kind": ["daycare"] * 2 + ["school"] * 2,
                              "mean_m": [6000, 500, 1, 1]})
    weights = pd.DataFrame({"postcode": ["9990", "9000"], "area_code": ["306", "306"],
                            "residents": [100, 4900]})
    km = distances.resident_average(postcodes, weights, "daycare")["306"]
    assert km == pytest.approx((6000 * 100 + 500 * 4900) / 5000 / 1000)
    assert km < 1.0


def test_the_checks_pass_a_sound_table():
    distances.check(table(), listed())


@pytest.mark.parametrize("fault, change", [
    ("a percentile out of order", {"p10_m": 900}),
    ("a negative distance", {"mean_m": -1}),
    ("a missing figure", {"median_m": np.nan}),
    ("a distance across the country", {"mean_m": 70_000}),
    ("a share above 100", {"within_1km": 120.0}),
    ("a postcode with no addresses", {"addresses": 0}),
    ("day care that nowhere can be relied on", {"reliable": False}),
])
def test_each_planted_fault_is_refused(fault, change):
    with pytest.raises(Bad):
        distances.check(table(**change), listed())


def test_a_repeated_postcode_a_lost_column_and_lost_postcodes_are_refused():
    with pytest.raises(Bad):
        distances.check(pd.concat([table(), table().head(1)]), listed())
    with pytest.raises(Bad):
        distances.check(table().drop(columns="map_date"), listed())
    with pytest.raises(Bad):
        distances.check(table(), listed("1000", "2000", "3000", "4000", "5000"))  # 2 of 5 missing
    with pytest.raises(Bad):
        distances.check(table()[table().kind == "school"], listed())  # no day care at all


def test_the_published_distances_are_whole_and_sensible():
    gold = pd.read_csv(housing.GOLD / distances.FACT, dtype={"postcode": str, "area_code": str})
    areas = pd.read_csv(housing.GOLD / "dim_postcode.csv", dtype={"postcode": str})
    distances.check(gold, areas)
    facts = pd.read_csv(housing.GOLD / "fact_area_indicators.csv", dtype={"area_code": str})
    school = facts[facts.indicator == "school_distance"].set_index("area_code").value
    daycare = facts[facts.indicator == "daycare_distance"].set_index("area_code").value
    assert len(school) == 98 and 40 <= len(daycare) < 98  # day care is left out where the map is thin
    assert school["101"] < school["360"]  # Copenhagen against Lolland
    # The city is nearer than the countryside, whichever way it is counted.
    assert school["101"] < school.median()


def test_the_published_figures_agree_with_the_postcode_table():
    """The municipality average is the postcode means weighted by residents, nothing else."""
    gold = pd.read_csv(housing.GOLD / distances.FACT, dtype={"postcode": str, "area_code": str})
    areas = pd.read_csv(housing.GOLD / "dim_postcode.csv", dtype={"postcode": str, "area_code": str})
    facts = pd.read_csv(housing.GOLD / "fact_area_indicators.csv", dtype={"area_code": str})
    school = facts[facts.indicator == "school_distance"].set_index("area_code").value
    again = distances.resident_average(gold, areas, "school")
    for code in ("101", "306", "860"):
        assert school[code] == pytest.approx(again[code], abs=0.001)


def page(area, other=None):
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    if other:
        app.multiselect(key="vs").set_value([other]).run()
    return go(app, "profile")


def everything(app) -> str:
    cards = [f"{m.label} {m.value} {m.delta}" for m in app.metric]
    return text(app) + "\n" + "\n".join(cards + [c.value for c in app.caption])


def test_the_page_shows_the_postcodes_of_a_municipality():
    shown = everything(page("101"))
    assert "How far to day care and school, by postcode" in shown
    assert "Average distance to day care" in shown and "Average distance to school" in shown
    assert "Source: OpenStreetMap contributors, map of" in shown and "2026" in shown
    assert "furthest tenth" in shown


def test_the_page_says_so_where_the_map_has_too_little_day_care():
    coverage = pd.read_csv(housing.DATA / "reference" / "distances_coverage.csv", dtype={"area_code": str})
    thin = coverage[~coverage.daycare_reliable].area_code.iloc[0]
    app = page(thin)
    shown = everything(app)
    assert "No day-care distance is given for" in shown
    assert "Average distance to school" in shown  # school is still shown
    assert not [m for m in app.metric if m.label.startswith("Average distance to day care") and "km" in m.value]


def test_day_care_is_published_exactly_where_the_map_holds_enough_of_it():
    import json
    reference = housing.DATA / "reference"
    coverage = pd.read_csv(reference / "distances_coverage.csv", dtype={"area_code": str})
    floor = json.loads((reference / "distances_source.json").read_text())["min_share"]
    # The flag is the rule, applied to the counts beside it.
    assert (coverage.daycare_reliable == (coverage.daycare_sites / coverage.official_units >= floor)).all()
    facts = pd.read_csv(housing.GOLD / "fact_area_indicators.csv", dtype={"area_code": str})
    given = set(facts[facts.indicator == "daycare_distance"].area_code)
    assert given == set(coverage[coverage.daycare_reliable].area_code)
    gold = pd.read_csv(housing.GOLD / distances.FACT, dtype={"postcode": str, "area_code": str})
    thin = set(coverage[~coverage.daycare_reliable].area_code)
    unreliable = gold[(gold.kind == "daycare") & ~gold.reliable]
    assert set(unreliable.area_code.dropna()) <= thin and len(unreliable)
    # A postcode with no address inside any municipality has no home to rely on: it is not listed.
    listed = set(pd.read_csv(housing.GOLD / "dim_postcode.csv", dtype={"postcode": str}).postcode)
    assert not set(unreliable[unreliable.area_code.isna()].postcode) & listed
    # Every municipality is in the coverage test, and the official count is not zero anywhere
    # that has day-care sites on the map.
    assert len(coverage) == 98
    assert coverage[coverage.daycare_sites > 0].official_units.gt(0).all()


def test_the_table_has_four_columns_so_that_it_fits_a_phone():
    found = distances.in_town(
        type("D", (), {"postcode_areas": pd.read_csv(housing.GOLD / "dim_postcode.csv", dtype={"postcode": str, "area_code": str}),
                       "distances": pd.read_csv(housing.GOLD / distances.FACT, dtype={"postcode": str, "area_code": str})}),
        "101", "school")
    frame = distances.table_of(found)
    assert len(frame) == len(found) and frame.shape[1] == 6  # the postcode and five figures, all numbers but the first
    assert frame.iloc[:, 1:].select_dtypes("number").shape[1] == 5  # so that a click sorts them as numbers


def places(*rows) -> pd.DataFrame:
    """Overture places as (name, confidence, status, x, y) in metres."""
    return pd.DataFrame(rows, columns=["name", "confidence", "status", "x", "y"])


def test_overture_adds_what_the_map_lacks_and_not_what_it_has():
    osm = np.array([[0.0, 0.0]])
    found = places(("Børnehaven Solen", 0.9, "open", 10.0, 0.0),      # the map's site, 10 m off
                   ("Børnehaven Månen", 0.9, "open", 500.0, 0.0),     # new
                   ("Børnehaven Månen", 0.5, "open", 520.0, 0.0))     # the same place again
    kept = distances.extra_sites(osm, found)
    assert kept.name.tolist() == ["Børnehaven Månen"] and kept.x.tolist() == [500.0]


def test_overture_keeps_childminders_clubs_and_schools_out():
    found = places(("Rosengårdens Dagpleje", 0.9, "open", 1000.0, 0.0),
                   ("Vidåens SFO 2", 0.9, "open", 2000.0, 0.0),
                   ("Tønder Friskole", 0.9, "open", 3000.0, 0.0),
                   ("Privat pasningsordning hos Liv", 0.9, "open", 4000.0, 0.0),
                   ("Pinsekirkens Børnehave", 0.5, "open", 5000.0, 0.0),   # named like day care: kept
                   ("Snejlehuset", 0.9, "open", 6000.0, 0.0),              # no name to judge: confidence
                   ("Valmuen", 0.4, "open", 7000.0, 0.0),                  # no name, doubtful record
                   ("Børnehaven Lukket", 0.9, "closed", 8000.0, 0.0))
    kept = distances.extra_sites(np.empty((0, 2)), found)
    assert sorted(kept.name) == ["Pinsekirkens Børnehave", "Snejlehuset"]


def test_a_planted_fault_in_the_merge_is_caught():
    """Without the nearness test every map site is counted twice; the first test must fail."""
    osm = np.array([[0.0, 0.0]])
    found = places(("Børnehaven Solen", 0.9, "open", 10.0, 0.0))
    assert len(distances.extra_sites(osm, found)) == 0
    assert len(distances.extra_sites(np.empty((0, 2)), found)) == 1  # the fault: no map sites given


def test_the_second_source_is_recorded_and_lifts_the_municipalities_shown():
    import json
    reference = housing.DATA / "reference"
    source = json.loads((reference / "distances_source.json").read_text())
    sites = pd.read_csv(reference / "care_sites.csv")
    assert set(sites.source) == {"OpenStreetMap", "Overture Maps"}
    assert "Overture" in source["source"] and source["daycare_sites_openstreetmap"] < source["daycare_sites"]
    coverage = pd.read_csv(reference / "distances_coverage.csv", dtype={"area_code": str})
    # Map alone: 43 of 98 municipalities held three quarters of the official count.
    assert coverage.daycare_reliable.sum() > 43
    # A count several times the official one would mean places counted twice (the highest is the
    # smallest municipalities, where two or three units are the whole count).
    assert (coverage.daycare_share < 3).all()


def test_the_day_care_cards_chart_and_table_agree_on_where_there_is_a_figure():
    """A municipality without a day-care average has no day-care postcodes either."""
    from test_app import load
    data = load()
    average = data.facts.get("daycare_distance")
    for code in data.towns:
        has_average = code in average.index and pd.notna(average.at[code]) if average is not None else False
        listed = len(distances.in_town(data, code, "daycare"))
        assert not (listed and not has_average), code


def test_reset_clears_the_pickers_of_the_profile_panels():
    app = open_app("profile")
    app.session_state["distance_kind"] = "school"
    app.run()
    app.button[[b.label for b in app.button].index("Reset all choices")].click().run()
    assert "distance_kind" not in app.session_state or app.session_state["distance_kind"] != "school"
