"""What the dashboard audit of 11 December 2026 found, each pinned."""

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import area_profile
import by_postcode
import context
from test_app import go, load, open_app, text


def test_the_sentence_names_only_postcodes_that_lie_mostly_in_the_town():
    found = pd.DataFrame({"label": ["Next door", "B", "C"], "price": [90_000, 40_000, 20_000],
                          "sales": [60, 50, 60], "share": [0.15, 0.9, 0.9]})
    words = by_postcode.summary(found, "Town")
    assert "**B**" in words and "Next door" not in words


def future():
    app = open_app()
    app.session_state["part"] = "future"
    return go(app, "nature")


@pytest.mark.parametrize("period, years", [("2041-2070", "2041 to 2070"),
                                           ("2071-2100", "2071 to 2100")])
def test_the_climate_sentence_follows_the_period_chosen(period, years):
    app = future()
    app.radio(key="ahead").set_value(period).run()
    sentence = next(m.value for m in app.markdown if m.value.startswith("With "))
    assert years in sentence


def test_the_climate_ahead_says_what_has_already_happened():
    assert "already been reached" in text(future()) or "already happened" in text(future())


def test_a_shared_place_is_said_to_be_shared():
    assert area_profile.standing_among(0, [0, 0, 0, 4]) == "Joint lowest of all 4, with 2 others"
    assert area_profile.standing_among(4, [0, 1, 4, 4]) == "Joint highest of all 4, with 1 other"


def test_nothing_stands_out_when_more_than_five_share_the_place():
    data = load()
    labels = {i.label: i.key for i in context.INDICATORS}
    for town in data.towns:
        for line in area_profile.stands_out(data, town):
            key = labels[line.split("**")[1]]
            everyone = data.facts.reindex(data.towns)[key].dropna()
            mine = data.facts.at[town, key]
            assert (everyone >= mine).sum() <= 5 or (everyone <= mine).sum() <= 5, (town, line)


def test_the_label_beside_a_postcode_bar_is_short_enough_for_a_phone():
    assert len(by_postcode.bar_text(77_039, 12, True)) <= 13
    assert len(by_postcode.bar_text(77_039, 12, False)) <= 13


def test_the_nature_ranking_is_a_table_that_sorts_and_holds_the_chosen_town():
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    go(app, "nature")
    frame = next(d.value for d in app.dataframe if "Flood, %" in d.value.columns)
    assert list(frame.columns) == ["Rank", "Municipality", "Flood, %", "Natura, %", "Bathing spots",
                                   "Forest, %", "Heath, %", "Lakes, %", "Beach, km"]
    # Odense's part of the country first: a short list, its places still those among all 98
    assert "Odense" in set(frame["Municipality"]) and 5 < len(frame) < 30
    assert frame["Rank"].is_monotonic_increasing and frame["Rank"].max() > len(frame)
    assert frame.select_dtypes("number").shape[1] == 8  # numbers stay numbers, so a click sorts them
    app.session_state["listed_held"] = []  # no part picked: every municipality
    app.run()
    frame = next(d.value for d in app.dataframe if "Flood, %" in d.value.columns)
    assert len(frame) == 98 and list(frame["Rank"]) == list(range(1, 99))


@pytest.mark.parametrize("old, view", [
    ("🗺️ Find an area", "find"), ("🌳 Nature & risk", "nature"), ("💰 Can I afford it?", "afford"),
])
def test_a_link_shared_while_the_menu_had_emojis_still_opens_its_page(old, view):
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["view"] = old
    app.run()
    assert not app.exception
    assert app.session_state["view"] == view


def test_all_denmark_says_why_there_are_no_land_figures():
    app = open_app()
    app.selectbox(key="area").set_value("000").run()
    go(app, "nature")
    assert not app.metric
    assert any("not for All Denmark" in i.value for i in app.info)


def test_a_figure_that_rounds_to_a_whole_number_is_written_whole():
    """Albert, 29 December 2026: whole numbers are never shown as decimals, so 2.958 is "3" beside 3.8, not "3.0".
    This replaces the page audit's rule of 22 December 2026, which kept "3.0"."""
    assert area_profile.text(2.958, 1) == "3"
    assert area_profile.text(1.968, 1) == "2"
    assert area_profile.text(2.94, 1) == "2.9"
    assert area_profile.text(30, 1) == "30" and area_profile.text(30.0, 2) == "30"
    assert area_profile.text(13.24, 1) == "13.2"



def test_a_missing_figure_is_a_dash_without_a_unit():
    assert area_profile.with_unit(area_profile.text(None, 1), "km") == "—"
    assert area_profile.with_unit("4.2", "km") == "4.2 km"
