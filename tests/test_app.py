"""The page draws for every choice, and the filters behave as a reader expects."""

import datetime as dt

import pytest
from streamlit.testing.v1 import AppTest

import housing
import market
import views


def open_app(view=None):
    app = AppTest.from_file("../app.py", default_timeout=60).run()
    if view:
        go(app, view)
    return app


def go(app, view):
    app.session_state["view"] = view
    app.run()
    assert not app.exception
    return app


def table(app, first_header):
    return next(m.value for m in app.markdown if m.value.startswith(f"| {first_header}"))


def rows(markdown):
    return [[c.strip(" *🔵🟠") for c in line.split("|")[1:-1]] for line in markdown.splitlines()[2:]]


@pytest.mark.parametrize("kind", list(housing.PROPERTY_TYPES))
def test_every_area_draws(kind):
    app = open_app()
    app.radio(key="type").set_value(kind).run()
    app.radio(key="from").set_value("1992").run()
    for area in market.load_areas().area_code:
        app.selectbox(key="area").set_value(area).run()
        assert not app.exception, (area, kind)


@pytest.mark.parametrize("view", ["ranking", "official", "about"])
@pytest.mark.parametrize("area", ["000", "01", "084", "101", "147", "370", "400"])
def test_every_view_draws(view, area):
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    for kind in housing.PROPERTY_TYPES:
        go(app, "price")
        app.radio(key="type").set_value(kind).run()
        go(app, view)


def test_the_page_opens_on_copenhagen_with_the_published_figures():
    fact, _, _ = market.load()
    row = market.latest(fact, "0111").set_index("area_code").loc["101"]
    app = open_app()
    assert app.metric[0].value == f"{row.price_per_m2:,.0f}"
    assert app.metric[0].delta == f"{row.change_1y:+.1f}% in a year"
    assert any(f"DKK {row.price_per_m2:,.0f} per m²" in m.value for m in app.markdown)


def test_choices_survive_a_change_of_view_and_back():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    app.radio(key="type").set_value("2103").run()
    app.selectbox(key="vs").set_value("330").run()
    app.radio(key="from").set_value("5y").run()
    for view in ("ranking", "official", "about", "price"):
        go(app, view)
    assert (app.selectbox(key="area").value, app.radio(key="type").value) == ("370", "2103")
    assert app.selectbox(key="vs").value == "330"
    assert app.radio(key="from").value == "5y"


def test_reset_puts_every_filter_back():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    app.radio(key="type").set_value("0801").run()
    app.selectbox(key="vs").set_value("330").run()
    app.button[[b.label for b in app.button].index("Reset")].click().run()
    assert app.selectbox(key="area").value == "101"
    assert app.radio(key="type").value == "0111"
    assert app.selectbox(key="vs").value is None


def test_the_comparison_reaches_the_table_and_the_ranking():
    app = open_app()
    app.selectbox(key="vs").set_value("370").run()
    assert "Næstved" in table(app, "|").splitlines()[0]
    go(app, "ranking")
    ranking = table(app, "#")
    # Næstved is not in Greater Copenhagen, yet it is still shown and marked.
    assert "🟠 **Næstved**" in ranking and "🔵 **Copenhagen**" in ranking


def test_the_ranking_follows_the_area_picked():
    app = open_app("ranking")
    assert app.radio(key="group").value == "gc"
    app.selectbox(key="area").set_value("370").run()
    assert app.radio(key="group").value == "zealand"
    assert "🔵 **Næstved**" in table(app, "#")


def test_a_choice_with_no_price_says_why_and_offers_the_wider_area():
    app = open_app()
    app.radio(key="type").set_value("0801").run()
    app.selectbox(key="area").set_value("147").run()
    assert "fewer than five sales" in app.warning[0].value
    assert app.metric[0].value == "—"
    offer = next(b for b in app.button if b.label.startswith("Show "))
    offer.click().run()
    assert app.selectbox(key="area").value != "147"
    assert app.metric[0].value != "—"
    assert not app.warning


def test_a_missing_price_is_a_dash_never_zero():
    app = open_app("ranking")
    app.radio(key="type").set_value("0801").run()
    app.radio(key="group").set_value("all").run()
    prices = [row[2] for row in rows(table(app, "#"))]
    assert len(prices) == 46
    assert "—" in prices and "0" not in prices


def test_the_official_view_shows_a_municipality_as_its_province_and_says_so():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    go(app, "official")
    assert any("includes Næstved" in c.value for c in app.caption)
    assert any("West and South Zealand" in m.value for m in app.markdown)


def test_the_page_says_when_a_newer_quarter_should_be_out():
    data = views.load(views.data_version())
    row = data.latest["0111"].iloc[0]
    end = dt.date(int(row.year), int(row.quarter) * 3, 28)
    assert not views.overdue(data, end + dt.timedelta(days=90))
    assert views.overdue(data, end + dt.timedelta(days=300))


def test_the_about_view_has_no_filters_that_do_nothing():
    app = open_app("about")
    assert not app.selectbox and not app.radio


def test_an_area_is_listed_by_the_same_words_whatever_else_is_chosen():
    """A link stores these words; labels that changed sent readers back to Copenhagen."""
    app = open_app()
    before = app.selectbox(key="area").options
    app.radio(key="type").set_value("0801").run()
    assert app.selectbox(key="area").options == before


def test_a_price_missing_despite_sales_is_not_blamed_on_too_few():
    data = views.load(views.data_version())
    for kind, latest in data.latest.items():
        hidden = latest[latest.price_per_m2.isna() & (latest.sales >= 5)]
        hidden = [c for c in hidden.index if c in data.codes]
        if hidden:
            app = open_app()
            app.radio(key="type").set_value(kind).run()
            app.selectbox(key="area").set_value(hidden[0]).run()
            assert "No price" in app.warning[0].value
            assert "fewer than five" not in app.warning[0].value
            return


def test_a_comparison_the_official_figures_cannot_show_is_explained():
    app = open_app()
    app.selectbox(key="vs").set_value("147").run()  # Frederiksberg, same province as Copenhagen
    go(app, "official")
    assert any("same area" in c.value for c in app.caption)
