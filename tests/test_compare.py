"""Several areas can be compared with the chosen one, against Denmark and the typical municipality."""

import json
from pathlib import Path

import pandas as pd

import area_profile
import theme
import views
from test_app import go, load, open_app, text


def compare(others, reference="national", page="price"):
    app = open_app()
    app.multiselect(key="vs").set_value(others).run()
    app.session_state["ref"] = reference
    return go(app, page)


def lines(app):
    return [t.get("name") for chart in app.get("plotly_chart") for t in json.loads(chart.proto.spec)["data"]]


def test_the_selection_holds_up_to_three_areas_and_the_first_is_the_one_the_single_views_use():
    pick = views.Selection(area="101", kind="0111", others=("147", "157", "165"), reference="both")
    assert pick.codes == ("101", "147", "157", "165")
    assert pick.other == "147"
    assert pick.national and pick.typical
    assert views.Selection(area="101", kind="0111").other is None
    assert theme.MAX_COMPARED == 3


def test_three_areas_are_three_more_lines_each_with_its_own_colour_and_dash():
    colours = [theme.compared(k) for k in range(theme.MAX_COMPARED)]
    assert len({c[0] for c in colours}) == 3 and len({c[1] for c in colours}) == 3
    app = compare(["147", "157", "165"])
    names = lines(app)
    for code in ("147", "157", "165"):
        assert load().names[code] in names, names


def test_the_typical_municipality_is_the_middle_municipality_each_quarter():
    data = load()
    frame = data.m2[data.m2.property_code == "0111"]
    both = views.with_median(data, frame)
    middle = both[both.area_code == area_profile.MEDIAN].set_index("date").price_per_m2
    towns = frame[frame.area_code.isin(data.towns)]
    expected = towns.groupby("date").price_per_m2.median()
    pd.testing.assert_series_equal(middle.sort_index(), expected.sort_index(), check_names=False)


def test_the_reference_chooses_denmark_the_typical_municipality_or_both():
    data = load()
    for reference, national, typical in (("national", True, False), ("median", False, True), ("both", True, True)):
        names = lines(compare([], reference))
        assert (data.names["000"] in names) == national, reference
        assert ("Typical municipality" in names) == typical, reference


def test_the_typical_municipality_is_the_median_of_the_municipalities_for_every_measure():
    data = load()
    for key in ("income", "unemployment", "land_tax"):
        expected = data.facts.reindex(data.towns)[key].median()
        assert area_profile.value(data, area_profile.MEDIAN, key) == expected


def test_a_profile_card_names_each_area_compared_and_the_typical_municipality():
    app = compare(["147", "157"], "both", "profile")
    page = text(app)
    assert "Typical municipality:" in page
    assert load().names["147"] in page and load().names["157"] in page


def test_the_profile_can_be_read_as_one_table_with_the_rank_of_every_measure():
    app = open_app()
    go(app, "profile")
    app.session_state["layout"] = "table"
    app.run()
    frame = max(app.dataframe, key=lambda d: len(d.value)).value
    assert {"Measure", "Section"} <= set(frame.columns)
    assert any(c.startswith("Rank of") for c in frame.columns) and "Higher than, %" in frame.columns
    assert frame.select_dtypes("number").shape[1] >= 2  # rank and share stay numbers, so a click sorts them
    assert any(c.startswith("Rank of") for c in frame.columns)
    assert len(frame) >= 10


def test_the_matches_are_a_table_that_sorts_and_a_row_is_a_click_away():
    app = open_app()
    go(app, "find")
    frame = max(app.dataframe, key=lambda d: len(d.value)).value
    assert len(frame) > 20 and "Municipality" in frame.columns
    assert frame.select_dtypes("number").shape[1] >= 3  # numbers stay numbers, so a click sorts them as numbers


def test_a_colour_bar_starts_and_ends_on_round_numbers_that_hold_the_data():
    low, high, ticks = theme.scale_ends([5436, 18815, 70117])
    assert low <= 5436 and high >= 70117 and ticks[0] == low and ticks[-1] == high
    assert all(b > a for a, b in zip(ticks, ticks[1:])) and 4 <= len(ticks) <= 8
    assert all(float(v).is_integer() for v in ticks)  # round steps: 0, 20000, 40000, ...
    low, high, ticks = theme.scale_ends([0.4, 7.9, 22.3])
    assert low == 0 and high >= 22.3 and len(set(ticks)) == len(ticks)
    bar = theme.legend_bar("Price", values=[5436, 70117])
    assert bar["tickvals"][0] <= 5436 and bar["tickvals"][-1] >= 70117 and len(bar["ticktext"]) == len(bar["tickvals"])
    assert theme.scale_range([5436, 70117]) == {"zmin": low if False else theme.scale_ends([5436, 70117])[0],
                                                "zmax": theme.scale_ends([5436, 70117])[1]}
    bar = theme.legend_bar("Holiday homes", "%", values=[0.2, 58.0])
    assert all(text.endswith("%") for text in bar["ticktext"]) and "ticksuffix" not in bar  # the unit is not lost


def test_a_price_chart_with_gaps_says_why_the_line_breaks():
    """Dragør has no flat price in most quarters because the source withholds a price below five sales."""
    app = open_app()
    app.selectbox(key="area").set_value("155").run()
    app.radio(key="type").set_value("2103").run()
    assert not app.exception
    captions = " ".join(c.value for c in app.caption)
    assert "fewer than five sales" in captions and "Dragør" in captions


def test_land_tax_history_stops_at_the_2024_reform_and_the_dark_chip_is_readable():
    import tomllib
    import views
    frame = pd.DataFrame({"indicator": ["land_tax"] * 3 + ["income"], "area_code": ["101"] * 4,
                          "year": [2023, 2024, 2025, 2023], "value": [34.0, 5.1, 5.0, 1.0]})
    kept = views.comparable(frame)
    assert sorted(kept[kept.indicator == "land_tax"].year) == [2024, 2025]
    assert 2023 in set(kept[kept.indicator == "income"].year), "only land tax is cut"
    colour = tomllib.loads((Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml").read_text())["theme"]["dark"]["primaryColor"]
    rgb = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    assert 1.05 / (0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] + 0.05) >= 4.5, "white text on the chip"
