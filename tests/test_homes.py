"""The home types page: the counts and shares are the publisher's, and nothing is invented."""

import pandas as pd
import pytest

import context
import homes
import housing
from test_app import go, open_app, text


def stock():
    return pd.read_csv(housing.GOLD / "fact_home_stock.csv", dtype={"area_code": str})


def page(area, other=None):
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    if other:
        app.multiselect(key="vs").set_value([other]).run()
    return go(app, "homes")


def everything(app) -> str:
    """The text of the page: its markdown and its figure cards."""
    cards = [f"{m.label} {m.value} {m.delta}" for m in app.metric]
    captions = [c.value for c in app.caption]
    return text(app) + "\n" + "\n".join(cards + captions)


def test_the_page_states_the_counts_of_the_building_register():
    now = stock()
    now = now[(now.year == now.year.max()) & (now.area_code == "306")]
    holiday = now[now.type == "holiday"].homes.sum()
    homes_here = now[now.type != "holiday"].homes.sum()
    shown = everything(page("306"))
    assert f"{holiday:,}" in shown and f"{homes_here:,}" in shown
    assert f"{holiday / (holiday + homes_here) * 100:.1f}% of dwellings" in shown
    assert "Statistics Denmark, table BOL101" in shown


def test_the_second_area_gets_its_own_line_and_bar():
    app = page("306", "270")
    figures = [c for c in app.get("plotly_chart")]
    assert figures  # the mix, the trend, the counts and the map
    assert "Odsherred" in text(app) and "Gribskov" in text(app)


def test_a_wider_area_draws_its_counts_too():
    shown = everything(page("000"))
    assert "Home types in All Denmark" in shown
    assert "Holiday homes" in shown


def test_the_years_the_publisher_left_out_are_said_not_filled():
    shown = everything(page("306"))
    assert "no figures for 2021 and 2022" in shown
    years = homes.by_year("x", stock())
    assert not {2021, 2022} & set(years.year)


def test_empty_homes_are_the_homes_with_no_one_registered_and_holiday_homes_are_left_out(tmp_path):
    now = stock()
    now = now[(now.year == now.year.max()) & (now.area_code == "306") & (now.type != "holiday")]
    expected = now[now.lived_in == "no"].homes.sum() / now.homes.sum() * 100
    frame = pd.read_csv(housing.GOLD / "fact_area_indicators.csv", dtype={"area_code": str})
    found = frame[(frame.area_code == "306") & (frame.indicator == "empty_homes")].value.iloc[0]
    assert found == pytest.approx(expected, abs=0.001)


def test_every_measure_on_the_page_is_a_published_indicator():
    for key in homes.TREND:
        assert key in context.BY_KEY
    for key, _ in homes.MIX:
        assert key in context.BY_KEY


def test_a_map_legend_has_numbered_breaks_and_room_below_the_map():
    import theme
    bar = theme.legend_bar("Holiday homes, % of dwellings", "%")
    assert bar["ticks"] == "outside" and bar["nticks"] >= 5 and bar["ticksuffix"] == "%"
    assert bar["title"]["side"] == "bottom"  # the title cannot cover the map
    assert bar["y"] == 0 and bar["yanchor"] == "top"
    # The numbers are drawn under the bar, so without a bottom margin they are cut off.
    assert theme.MAP_MARGIN["b"] >= 70
    assert bar["tickfont"]["size"] >= 12 and bar["title"]["font"]["size"] >= 12


def test_every_ranked_table_marks_the_chosen_area_by_shading_its_row():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for name in ("homes.py", "finder.py", "nature.py"):
        source = (root / name).read_text()
        assert not re.search(r"\[●\][^\n]{0,3}\*\*\{", source), name   # no dot before a name
        assert "shade=" in source, name  # the chosen row is tinted in the table that sorts

