"""Weather, power, postcodes and the pages that show them, with faults planted."""

import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import area_profile
import by_postcode
import climate
import context
import extract
import pipeline
import postcodes
import views
import weather
from test_app import go, load, open_app, text
from test_pipeline import REAL, Fake, edit, held, first, refused  # noqa: F401


def lines(text_, keep):
    """The file with its header and the rows ``keep`` accepts."""
    header, *rows = text_.strip().split("\n")
    return "\n".join([header, *(r for r in rows if keep(r.split(";")))]) + "\n"


# --- weather and power: a faulted delivery is refused --------------------------------------

WEATHER, POWER = weather.WEATHER_FILE, weather.POWER_FILE
NEWEST = str(weather.yearly(REAL).year.max())


@pytest.mark.parametrize("change, match", [
    (lambda t: "<html>busy</html>", "web page"),
    (lambda t: t.replace("municipalityId", "kommune", 1), "lost the column"),
    (lambda t: lines(t, lambda r: r[1] != "bright_sunshine"), "missing bright_sunshine"),
    (lambda t: lines(t, lambda r: not (r[0] == "0461" and r[2] == NEWEST)), "municipalities missing"),
    (lambda t: t + f"0461;mean_temp;{NEWEST};4.5\n", "twice"),
    (lambda t: t + "0461;mean_temp;1800;99\n", "outside"),
])
def test_a_faulted_weather_file_is_refused(held, change, match):
    refused(held, edit(WEATHER, change), match)


@pytest.mark.parametrize("change, match", [
    (lambda t: "<html>busy</html>", "web page"),
    (lambda t: lines(t, lambda r: int(r[1]) < 300), "only"),
    (lambda t: t + t.strip().split("\n")[-1] + "\n", "twice"),
    (lambda t: t + "1999-01-01;999;1;1\n", "more than one month"),
])
def test_a_faulted_power_file_is_refused(held, change, match):
    refused(held, edit(POWER, change), match)


def test_an_exact_repeat_from_dmi_is_dropped(monkeypatch):
    figure = {"properties": {"municipalityId": "0461", "from": "2025-01-01", "value": 9.9}}
    monkeypatch.setattr(extract, "_get", lambda url: json.dumps({"features": [figure, figure]}))
    answer = extract._weather()
    assert answer.count("0461;mean_temp;2025;9.9") == 1


def test_a_ten_year_average_needs_all_ten_years():
    raw = dict(REAL)
    raw[WEATHER] = lines(raw[WEATHER], lambda r: not (
        r[0] == "0000" and r[1] == "mean_temp" and r[2] == NEWEST))
    found = weather.indicators(raw, pd.Series({"000": 6_000_000.0, "461": 200_000.0}))
    assert "000" not in found["temperature"][0].index
    assert "461" in found["temperature"][0].index


# --- a publisher that gives no release date ------------------------------------------------

class Silent(Fake):
    """Energinet does not say when it last released."""

    def releases(self):
        found = super().releases()
        found["table_updated"]["ENERGINET"] = None
        return found


def stamps(root):
    return json.loads((root / "gold" / "sources.json").read_text())["table_updated"]


def test_the_power_file_gives_its_month_when_energinet_would_not(tmp_path):
    pipeline.run(tmp_path, Silent())
    assert stamps(tmp_path)["ENERGINET"] == extract.power_month(REAL[POWER])


def test_silence_keeps_the_date_already_published(held):
    before = stamps(held)["ENERGINET"]
    pipeline.run(held, Silent())
    assert stamps(held)["ENERGINET"] == before


def test_a_date_missing_from_what_is_published_does_not_stop_the_refresh(held):
    path = held / "gold" / "sources.json"
    published = json.loads(path.read_text())
    published["table_updated"]["ENERGINET"] = None
    path.write_text(json.dumps(published))
    assert pipeline.run(held, Fake()).startswith("published")
    assert stamps(held)["ENERGINET"]


# --- postcodes -----------------------------------------------------------------------------

def fact(rows):
    frame = pd.DataFrame(rows, columns=["postcode", "year", "quarter", "price_per_m2", "sales"])
    return frame.assign(property_code="0111", preliminary=False)


def test_a_years_price_weighs_each_quarter_by_its_sales():
    rows = [("5000", 2025, q, 10_000, 10) for q in (1, 2, 3, 4)]
    rows += [("5000", 2026, 1, 10_000, 30), ("5000", 2026, 2, 20_000, 10),
             ("5000", 2026, 3, None, 3), ("5000", 2026, 4, None, 2)]
    found = postcodes.last_year(fact(rows), "0111").loc["5000"]
    assert found.price == pytest.approx((10_000 * 30 + 20_000 * 10) / 40)
    assert (found.sales, found.quarters) == (45, 2)
    assert found.change == pytest.approx(25.0)


def test_no_change_is_shown_when_a_year_rests_on_few_sales():
    rows = [("5000", 2025, 4, 10_000, 6), ("5000", 2026, 4, 20_000, 6)]
    assert pd.isna(postcodes.last_year(fact(rows), "0111").loc["5000"].change)


def test_a_postcode_labelled_in_a_new_way_is_refused(held):
    refused(held, edit("bm011_1.px", lambda t: t.replace('"5000 ', '"DK-5000 ', 1)), "new way")


def test_the_sentence_never_names_a_postcode_with_few_sales():
    found = pd.DataFrame({"label": ["A", "B", "C"], "price": [90_000, 40_000, 20_000],
                          "sales": [3, 50, 60], "share": [1.0, 1.0, 1.0]})
    words = by_postcode.summary(found, "Town")
    assert "**B**" in words and "**C**" in words and "**A**" not in words


def test_every_municipality_has_its_postcodes():
    data = load()
    for town in data.towns:
        assert town in set(data.postcode_areas.area_code), town


def test_the_price_page_compares_the_postcodes_of_a_municipality():
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    assert "In Odense, a square metre in **5230 Odense M**" in text(app) or "**5" in text(app)
    assert any("Our yearly average" in c.value for c in app.caption)
    app.selectbox(key="area").set_value("000").run()
    assert any("Pick a municipality under Area to compare its postcodes" in c.value
               for c in app.caption)
    assert not app.exception


# --- climate -------------------------------------------------------------------------------

@pytest.mark.parametrize("part", ["weather", "future"])
@pytest.mark.parametrize("area", ["000", "07", "084", "101", "400", "461", "492"])
def test_the_climate_pages_draw_for_every_kind_of_area(part, area):
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    app.session_state["part"] = part
    go(app, "nature")
    shown = text(app) + "\n".join(i.value for i in app.info)
    assert "nan" not in shown.lower().split()
    if area in ("07", "084"):
        assert "Pick a municipality under Area" in shown


@pytest.mark.parametrize("scenario", list(climate.SCENARIOS))
@pytest.mark.parametrize("period", list(climate.PERIODS))
def test_every_scenario_and_period_draws(scenario, period):
    app = open_app()
    app.session_state["part"] = "future"
    go(app, "nature")
    app.radio(key="scenario").set_value(scenario).run()
    app.radio(key="ahead").set_value(period).run()
    assert not app.exception
    assert "Average temperature" in text(app)


def test_the_outlook_is_complete_for_every_municipality():
    data = load()
    for code in [*data.towns, "000"]:
        for scenario in climate.SCENARIOS:
            for period in climate.PERIODS:
                rows = climate.ahead(data, code, scenario, period)
                assert set(climate.AHEAD) <= set(rows.index), (code, scenario, period)
                assert rows.change.notna().all()


def test_the_record_starts_in_the_first_year_asked_for():
    """DMI filters on Danish new year, so asking from June of the first year lost it."""
    assert extract.weather_span().startswith(f"{weather.FIRST_YEAR - 1}-")
    assert weather.yearly(REAL).year.min() == weather.FIRST_YEAR


def test_a_difference_from_denmark_reads_as_english():
    assert climate.difference("frost_days", -1, 0) == "1 day fewer than Denmark"
    assert climate.difference("sunshine", 48, 0) == "48 hours more than Denmark"
    assert climate.difference("temperature", -0.2, 1) == "0.2 °C colder than Denmark"
    assert climate.difference("rain", -59, 0) == "59 mm less than Denmark"


def test_a_change_is_written_with_its_sign():
    assert climate.signed(1.51, "°C", 1) == "+1.5 °C"
    assert climate.signed(-25.53, "days", 0) == "-26 days"
    assert climate.signed(-0.2, "%", 0) == "0%"
    assert climate.signed(5.96, "%", 0) == "+6%"


# --- the dashboard rules ------------------------------------------------------------------

def test_a_link_to_an_area_that_does_not_exist_opens_copenhagen():
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["area"] = "Atlantis"
    app.run()
    assert not app.exception
    assert app.selectbox(key="area").value == "101"


def test_a_link_to_a_real_area_still_opens_it():
    data = load()
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["area"] = views.option(data, "461")
    app.run()
    assert app.selectbox(key="area").value == "461"


def test_every_new_chart_has_its_figures_as_a_table():
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    assert any("DKK per m²" in d.value.columns for d in app.dataframe)
    app.session_state["part"] = "weather"
    go(app, "nature")
    assert any("Temperature, °C" in d.value.columns for d in app.dataframe)
    app.session_state["part"] = "future"
    go(app, "nature")
    assert any("Years" in d.value.columns and "Very high" in d.value.columns for d in app.dataframe)


def test_a_postcode_with_few_sales_says_so_without_relying_on_the_shade():
    found = pd.DataFrame({"label": ["A"], "price": [50_000.0], "sales": [3], "change": [None]})
    frame = by_postcode.table_of(found)
    row = frame.iloc[0]
    assert row.iloc[0] == "A" and row.iloc[1] == 50_000 and pd.isna(row.iloc[2]) and row.iloc[3] == 3


# --- the profile for different buyers ------------------------------------------------------

def test_every_buyer_choice_lists_measures_that_exist():
    for key, (_, measures) in area_profile.AUDIENCES.items():
        assert set(measures) <= set(context.BY_KEY), key
        assert area_profile.chosen(key), key


@pytest.mark.parametrize("audience", list(area_profile.AUDIENCES))
def test_each_buyer_sees_their_own_measures(audience):
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    app.session_state["for"] = audience
    go(app, "profile")
    tiles = "".join(m.value for m in app.markdown if 'class="tiles"' in m.value)
    assert tiles.count('class="tile"') == len(area_profile.chosen(audience))


def test_every_page_states_its_question_and_the_readme_repeats_it():
    import views
    assert set(views.QUESTIONS) == set(views.VIEWS)
    from pathlib import Path
    readme = (Path(__file__).resolve().parent.parent / "readme.md").read_text()
    for key, question in views.QUESTIONS.items():
        assert question.endswith("?") and question in readme, key
    app = open_app()
    for key in views.VIEWS:
        go(app, key)
        assert views.QUESTIONS[key] in [c.value for c in app.caption], key


def test_the_profile_opens_on_a_short_list_and_everything_is_one_click_away():
    app = open_app("profile")
    tiles = "".join(m.value for m in app.markdown if 'class="tiles"' in m.value)
    assert tiles.count('class="tile"') == len(area_profile.AUDIENCES["key"][1]) <= 12
    assert len(area_profile.chosen("all")) > 40


def test_a_nearly_flat_line_is_drawn_nearly_flat_and_a_flat_one_flat():
    import re
    import theme
    def heights(values):
        svg = theme.spark(list(range(2016, 2016 + len(values))), values, "#000", "x")
        return [float(p.split(",")[1]) for p in re.search(r'points="([^"]+)"', svg).group(1).split()]
    assert set(heights([25.5] * 5)) == {12.0}
    swing = heights([25.5, 25.6, 25.5, 25.6, 25.5])
    assert max(swing) - min(swing) < 5 and max(heights([1, 2, 3, 4, 5])) - min(heights([1, 2, 3, 4, 5])) == 20
