"""One "Period" choice: a whole year or a quarter, on the pages whose figures go back."""

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import housing
import market
import views
from test_app import load, open_app, text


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
