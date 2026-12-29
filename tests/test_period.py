"""One "Period" choice: a whole year or a quarter, on the pages whose figures go back."""

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import context
import housing
import i18n
import market
import taxes
import views
from test_app import go, load, open_app, text


def test_a_year_is_the_quarters_weighted_by_the_homes_sold_and_a_quarter_without_a_price_weighs_nothing():
    rows = [("x", 2024, 1, 100.0, 10), ("x", 2024, 2, 200.0, 30), ("x", 2024, 3, None, 2), ("x", 2024, 4, 100.0, 10),
            ("x", 2023, 4, 100.0, 10)]
    fact = pd.DataFrame(rows, columns=["area_code", "year", "quarter", "price_per_m2", "sales"]).assign(
        property_code="0111", days_on_market=10.0, preliminary=False)
    found = market.yearly(fact, "0111", 2024).loc["x"]
    assert found.price_per_m2 == pytest.approx((100 * 10 + 200 * 30 + 100 * 10) / 50)
    assert found.sales == 52 and found.quarter == 0 and found.change_1y == pytest.approx(60.0)


def test_the_periods_offered_are_each_whole_year_and_its_quarters_newest_first():
    offered = views.periods(load(), 1992)
    assert offered[0] == views.NEWEST
    newest = int(load().m2.year.max())
    assert offered.index(str(newest - 1)) + 1 == offered.index(f"{newest - 1} Q4")  # the year, then its quarters
    assert "1992 Q1" in offered and str(newest) not in offered or load().m2[load().m2.year == newest].quarter.max() == 4


def test_a_period_sets_the_figures_of_that_time_and_leaves_the_rest():
    data = load()
    then = views.at_period(data, "2019")
    assert then.latest["0111"].year.iloc[0] == 2019 and then.now is data
    mine = data.history.query("area_code == '101' and indicator == 'income' and year == 2019").value.iloc[0]
    assert then.facts.at["101", "income"] == mine and then.periods["income"] == "2019"
    assert then.facts.at["101", "nature"] == data.facts.at["101", "nature"]  # no yearly figures: the newest stays
    assert views.at_period(data, "2019 Q3").latest["0111"].quarter.iloc[0] == 3
    assert views.at_period(data, views.NEWEST) is data


@pytest.mark.parametrize("view", ["price", "find", "profile", "afford"])
@pytest.mark.parametrize("chosen", ["2019", "2019 Q3"])
def test_every_page_with_a_period_draws_a_year_and_a_quarter(view, chosen):
    app = open_app(view)
    app.selectbox(key="period").set_value(chosen).run()
    assert not app.exception


def test_the_price_cards_of_a_year_say_the_year():
    app = open_app("price")
    before = app.metric[0].value
    app.selectbox(key="period").set_value("2019").run()
    assert app.metric[0].value not in (before, "—")
    assert any(m.value.startswith("####") and m.value.endswith(", 2019") for m in app.markdown)
    app.radio(key="type").set_value(housing.ALL_TYPES).run()
    assert not app.exception and "2019" in text(app)


@pytest.mark.parametrize("view", ["price", "find", "afford"])
@pytest.mark.parametrize("kind", ["0111", "0801", "all"])
def test_the_oldest_year_draws_on_every_price_page(view, kind):
    app = open_app(view)
    app.radio(key="type").set_value(kind).run()
    app.selectbox(key="period").set_value("1992").run()
    assert not app.exception


def test_a_past_period_is_not_called_this_quarter_and_an_owner_is_compared_with_the_newest_price():
    app = open_app("afford")
    app.radio(key="type").set_value("0801").run()  # no holiday homes in Copenhagen
    app.selectbox(key="period").set_value("2019").run()
    assert app.warning and all("this quarter" not in w.value for w in app.warning)
    app.radio(key="type").set_value("0111").run()
    newest = int(load().m2.year.max())
    assert app.selectbox(key="bought").options[0] == str(newest - 1)  # not the year before 2019
    assert any("today's interest rate" in c.value for c in app.caption)


def test_few_sales_in_a_year_are_not_called_a_quarter():
    data = views.at_period(load(), "2019")
    kind, few = next((kind, c) for kind, latest in data.latest.items() for c, row in latest.iterrows()
                     if row.sales < views.FEW_SALES and c in data.towns and row.price_per_m2 > 0)
    app = open_app("price")
    app.radio(key="type").set_value(kind).run()
    app.selectbox(key="area").set_value(few).run()
    app.selectbox(key="period").set_value("2019").run()
    assert any("that year" in c.value for c in app.caption)


def test_an_old_link_with_a_quarter_opens_that_quarter():
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["quarter"] = "2019 Q3"
    app.run()
    assert not app.exception and app.selectbox(key="period").value == "2019 Q3"


# --- Home types and Taxes: figures by year only -------------------------------------------

def _metric(app, start):
    return next(m for m in app.metric if m.label.startswith(start))


@pytest.mark.parametrize("view", ["homes", "tax"])
def test_a_yearly_page_offers_years_and_no_quarters(view):
    offered = open_app(view).selectbox(key="period").options
    assert not [o for o in offered if " Q" in o]
    assert ("2021" not in offered) if view == "homes" else ("2007" in offered)  # 2021 was not counted


def test_home_types_of_a_past_year_counts_that_year():
    data = load()
    app = open_app("homes")
    app.selectbox(key="period").set_value("2015").run()
    assert not app.exception
    then = data.stock[(data.stock.year == 2015) & (data.stock.area_code == "101") & (data.stock.type != "holiday")]
    homes = _metric(app, "Homes, 1 January 2015")
    assert homes.value == i18n.number(then.homes.sum())
    share = context.home_shares(data.stock, 2015)["flats"]["101"]
    assert _metric(app, "Flats").value.startswith(i18n.number(share, 1))
    assert any("in 2015" in c.value and "in 2010" in c.value for c in app.caption)  # the sentence ends in that year


def test_land_tax_of_a_past_year_and_no_change_is_worked_across_the_reform():
    data = load()
    app = open_app("tax")
    calculator = _metric(app, "Land tax a year").value
    app.selectbox(key="period").set_value("2019").run()
    assert not app.exception
    assert _metric(app, "Land tax 2019").value.startswith(i18n.number(taxes.history(data, '101', 'land')[2019], 1))
    assert "Every municipality, 2019" in text(app)
    assert _metric(app, "Land tax a year").value == calculator  # today's rules, whatever the period
    assert any("newest rates" in c.value for c in app.caption)
    assert taxes.every_municipality(data, taxes.REFORM)["Land tax, change"].isna().all()
    assert taxes.every_municipality(data, taxes.REFORM)["Municipal income tax %"].notna().all()
    app.selectbox(key="period").set_value(str(taxes.REFORM)).run()
    assert not app.exception and not _metric(app, f"Land tax {taxes.REFORM}").delta


@pytest.mark.parametrize("view,oldest", [("homes", "2010"), ("tax", "2007")])
def test_the_oldest_year_of_a_yearly_page_draws(view, oldest):
    app = open_app(view)
    app.selectbox(key="period").set_value(oldest).run()
    assert not app.exception and app.selectbox(key="period").value == oldest


def test_a_quarter_carried_to_a_yearly_page_becomes_its_year():
    app = open_app("price")
    app.selectbox(key="period").set_value("2019 Q3").run()
    go(app, "homes")
    assert app.selectbox(key="period").value == "2019"


def test_a_year_a_yearly_page_does_not_hold_falls_back_to_the_newest():
    app = open_app("price")
    app.selectbox(key="period").set_value("1992").run()
    go(app, "tax")  # no tax rates held for 1992
    assert app.selectbox(key="period").value == views.NEWEST


# --- Weather and Waste --------------------------------------------------------------------

def _weather(year=None):
    app = open_app("nature")
    app.session_state["part"] = "weather"
    app.run()
    if year:
        app.selectbox(key="period").set_value(year).run()
    assert not app.exception
    return app


def test_the_period_is_offered_on_the_weather_part_only():
    assert not [s for s in open_app("nature").selectbox if s.key == "period"]
    offered = _weather().selectbox(key="period").options
    assert "1992" in offered and not [o for o in offered if " Q" in o]


def test_the_weather_of_a_year_is_that_year_and_no_ten_year_average():
    data = load()
    mine = data.weather.query("area_code == '101' and measure == 'temperature' and year == 2015").value.iloc[0]
    app = _weather("2015")
    assert _metric(app, "Average temperature").value.startswith(i18n.number(mine, 1))
    assert "In 2015, the average temperature was" in text(app) and "In 2015, Copenhagen had" in text(app)
    assert any("that year alone" in c.value for c in app.caption)
    assert not any("averaged over" in c.value for c in app.caption)


def test_a_year_before_sunshine_was_recorded_shows_a_dash_not_a_zero():
    app = _weather("1992")
    assert _metric(app, "Sunshine").value == "—" and _metric(app, "Average temperature").value != "—"


def test_waste_of_a_year_averages_the_three_years_ending_then():
    app = open_app("circular")
    offered = app.selectbox(key="period").options
    assert "2015" in offered and "2014" not in offered  # the figures start in 2013
    app.selectbox(key="period").set_value("2017").run()
    assert not app.exception
    assert any("the average of 2015 to 2017" in c.value for c in app.caption)
