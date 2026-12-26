"""Every view draws for every kind of choice, and the filters behave as a reader expects."""

import datetime as dt
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import area_profile
import checklist
import context
import costs
import finder
import housing
import i18n
import market
import nature
import outlook
import rules
import sources
import taxes
import views


def open_app(view=None):
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    if view:
        go(app, view)
    return app


def go(app, view):
    app.session_state["view"] = view
    app.run()
    assert not app.exception
    return app


def text(app):
    return "\n".join(m.value for m in app.markdown)


def load():
    return views.load(views.data_version())


# --- every view, every kind of choice ----------------------------------------------------

@pytest.mark.parametrize("kind", list(housing.PROPERTY_TYPES))
def test_every_area_draws(kind):
    app = open_app()
    app.radio(key="type").set_value(kind).run()
    app.radio(key="from").set_value("1992").run()
    for area in market.load_areas().area_code:
        app.selectbox(key="area").set_value(area).run()
        assert not app.exception, (area, kind)


@pytest.mark.parametrize("view", [v for v in views.VIEWS if v != "price"])
@pytest.mark.parametrize("area", ["000", "01", "07", "084", "101", "147", "370", "400", "461", "492"])
def test_every_view_draws(view, area):
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    for kind in housing.PROPERTY_TYPES:
        go(app, "price")
        app.radio(key="type").set_value(kind).run()
        go(app, view)


# --- shared filters ------------------------------------------------------------------------

def test_the_page_opens_on_copenhagen_with_the_published_figures():
    fact, _, _ = market.load()
    row = market.latest(fact, "0111").set_index("area_code").loc["101"]
    app = open_app()
    assert app.metric[0].value == f"{row.price_per_m2:,.0f}"
    assert app.metric[0].delta == f"{row.change_1y:+.1f}% in a year"


def test_the_price_cards_can_be_read_for_an_earlier_quarter():
    """The cards showed only the newest quarter: the period buttons below them change the chart alone."""
    fact, _, _ = market.load()
    rows = fact[(fact.property_code == "0111") & (fact.area_code == "101")].set_index(["year", "quarter"])
    then, before = rows.loc[(2019, 3)].price_per_m2, rows.loc[(2018, 3)].price_per_m2
    app = open_app()
    app.selectbox(key="period").set_value("2019 Q3").run()
    assert not app.exception
    assert app.metric[0].value == f"{then:,.0f}"
    assert app.metric[0].delta == f"{(then / before - 1) * 100:+.1f}% in a year"
    assert app.metric[1].value == f"{rows.loc[(2019, 3)].sales:,.0f}"
    said = text(app)
    assert "2019 Q3" in said and "the price increased" in said and "has increased" not in said


def test_a_preliminary_count_of_homes_sold_is_not_set_against_a_final_one():
    """The newest quarters still miss late-registered sales, so "907, -34% in a year" for flats in Copenhagen
    (2026 Q3 against a final 1,364) read as a collapse that was only late paperwork (audit, 22 Dec 2026)."""
    fact, _, _ = market.load()
    newest = market.latest(fact, "0111").set_index("area_code").loc["101"]
    assert newest.preliminary
    app = open_app()
    assert app.metric[1].value == f"{newest.sales:,.0f}"
    assert app.metric[1].delta is None or "%" not in app.metric[1].delta
    app.selectbox(key="period").set_value("2019 Q3").run()
    assert "% in a year" in app.metric[1].delta   # final against final still shows the change


@pytest.mark.parametrize("view", ["find", "homes"])
def test_the_chosen_area_is_outlined_thinly_in_a_colour_no_value_can_have(view):
    """A thick outline in the ink colour filled Copenhagen and Frederiksberg on the dark map, where ink is near white,
    the top of the scale: it read as a price of 100,000 (audit, 22 Dec 2026)."""
    import theme
    app = open_app(view)
    outlines = [trace["marker"]["line"] for chart in app.get("plotly_chart")
                for trace in json.loads(chart.proto.spec)["data"] if trace.get("hoverinfo") == "skip"
                and trace.get("type") == "choropleth"]
    assert outlines, "the chosen area has an outline"
    scale = {c.lower() for p in (theme.LIGHT, theme.DARK) for c in p["ramp"] + [p["line"], p["land"]]}
    for line in outlines:
        assert line["color"].lower() not in scale and line["width"] <= 1.5
    # On the dark map pale means the top of the scale, so the dark mode outline is the chosen-area blue, darker
    # than the palest step (a thin white line still made Copenhagen and its islets a pale patch).
    light = lambda c: sum(int(c[i:i + 2], 16) for i in (1, 3, 5))
    assert light(theme.DARK["area"]) < light(theme.DARK["ramp"][-1]) < light(theme.DARK["ink"])
    for name in ("finder.py", "homes.py"):
        assert 'colour["area"] if colour is theme.DARK else colour["ink"]' in (Path(theme.__file__).parent / name).read_text()


def test_a_quarter_before_sales_were_published_shows_a_dash():
    app = open_app()
    app.selectbox(key="period").set_value("1992 Q1").run()
    assert not app.exception
    assert app.metric[1].value == "—"


def test_reset_brings_the_cards_back_to_the_newest_quarter():
    app = open_app()
    newest = app.metric[0].value
    app.selectbox(key="period").set_value("2019 Q3").run()
    next(b for b in app.button if b.label == "Reset all choices").click().run()
    assert app.metric[0].value == newest


@pytest.mark.parametrize("view, shown", [("price", ("area", "type", "vs")), ("profile", ("area", "vs")),
                                         ("find", ("area", "type")), ("nature", ("area",))])
def test_the_compared_areas_have_a_row_to_themselves(view, shown):
    rows = views.filter_rows(view, shown)
    placed = [name for row in rows for name in row]
    assert set(shown) <= set(placed) and len(placed) == len(set(placed))
    assert all(row == ["vs"] for row in rows if "vs" in row), rows


def test_choices_survive_a_change_of_view_and_back():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    app.radio(key="type").set_value("2103").run()
    app.multiselect(key="vs").set_value(["330"]).run()
    app.radio(key="from").set_value("5y").run()
    for view in ("find", "profile", "afford", "economy", "sources", "price"):
        go(app, view)
    assert (app.selectbox(key="area").value, app.radio(key="type").value) == ("370", "2103")
    assert app.multiselect(key="vs").value == ["330"]
    assert app.radio(key="from").value == "5y"


def test_reset_puts_every_choice_back():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    app.radio(key="type").set_value("0801").run()
    app.multiselect(key="vs").set_value(["330"]).run()
    app.button[[b.label for b in app.button].index("Reset all choices")].click().run()
    assert app.selectbox(key="area").value == "101"
    assert app.radio(key="type").value == "0111"
    assert app.multiselect(key="vs").value == []


def test_the_sources_view_has_no_filters_that_do_nothing():
    app = open_app("sources")
    assert not app.selectbox and not app.radio


def test_an_area_is_listed_by_the_same_words_whatever_else_is_chosen():
    """A link stores these words; labels that changed sent readers back to Copenhagen."""
    app = open_app()
    before = app.selectbox(key="area").options
    app.radio(key="type").set_value("0801").run()
    assert app.selectbox(key="area").options == before


# --- prices ------------------------------------------------------------------------------

def test_a_choice_with_no_price_says_why_and_offers_the_wider_area():
    app = open_app()
    app.radio(key="type").set_value("0801").run()
    app.selectbox(key="area").set_value("147").run()
    assert "fewer than five sales" in app.warning[0].value
    assert app.metric[0].value == "—"
    next(b for b in app.button if b.label.startswith("Show ")).click().run()
    assert app.selectbox(key="area").value != "147"
    assert app.metric[0].value != "—"
    assert not app.warning


def test_a_price_missing_despite_sales_is_not_blamed_on_too_few():
    data = load()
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


def test_the_official_figures_show_a_municipality_as_its_province_and_say_so():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    assert any("includes Næstved" in c.value for c in app.caption)
    app.selectbox(key="area").set_value("101").run()
    app.multiselect(key="vs").set_value(["147"]).run()  # Frederiksberg, same province
    assert any("same area" in c.value for c in app.caption)


def test_the_page_says_when_a_newer_quarter_should_be_out():
    data = load()
    row = data.latest["0111"].iloc[0]
    end = dt.date(int(row.year), int(row.quarter) * 3, 28)
    assert not views.overdue(data, end + dt.timedelta(days=90))
    assert views.overdue(data, end + dt.timedelta(days=300))


# --- find an area ------------------------------------------------------------------------

def test_filters_narrow_the_list_and_clearing_brings_everyone_back():
    app = open_app("find")
    everyone = len(load().towns)
    priced = int(finder.table(load(), "0111", 100)["price"].notna().sum())
    assert f"**{priced} of {everyone} municipalities**" in text(app)
    app.slider(key="budget").set_value(2.0).run()
    app.slider(key="green").set_value(15).run()
    data = load()
    keep, _ = finder.matches(finder.table(data, "0111", 100), [], 2.0, 40, 150, 15, rank_by="price")
    assert 0 < keep.sum() < everyone
    assert f"**{keep.sum()} of {everyone} municipalities**" in text(app)
    app.button[[b.label for b in app.button].index("Clear all filters")].click().run()
    assert f"**{priced} of {everyone} municipalities**" in text(app)


def test_every_match_really_passes_every_filter():
    frame = finder.table(load(), "0111", 100)
    keep, _ = finder.matches(frame, ["zealand"], 3.0, 30, 90, 10)
    passed = frame[keep]
    assert len(passed)
    assert (passed.group == "zealand").all() and (passed.home <= 3.0).all()
    assert (passed.commute <= 30).all() and (passed.crime <= 90).all() and (passed.nature >= 10).all()


def test_a_municipality_without_a_figure_is_left_out_and_counted():
    frame = finder.table(load(), "0801", 100)  # many have no holiday-home price
    keep, unknown = finder.matches(frame, [], 14.0, 40, 150, 0)
    assert unknown == int(frame.home.isna().sum()) > 0
    assert not frame[keep].home.isna().any()


def test_nothing_matching_says_what_to_do():
    app = open_app("find")
    app.slider(key="budget").set_value(0.5).run()
    app.slider(key="green").set_value(40).run()
    assert "Nothing matches" in app.info[0].value


# --- area profile ------------------------------------------------------------------------

def test_the_profile_shows_every_measure_and_the_comparison():
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    app.multiselect(key="vs").set_value(["157"]).run()
    go(app, "profile")
    app.session_state["for"] = "all"  # the default is the key figures; every measure is one click away
    app.run()
    page = text(app)
    for i in context.INDICATORS:
        assert i.label in page.replace("&#x27;", "'"), i.key
    assert "Gentofte:" in page


@pytest.mark.parametrize("mine, words", [
    (1, "The lowest of all 4"), (4, "The highest of all 4"), (3, "Higher than 2 of the other 3"),
])
def test_where_a_municipality_stands_is_said_in_plain_words(mine, words):
    assert area_profile.standing_among(mine, [1, 2, 3, 4]) == words


def test_a_figure_not_published_is_a_dash_never_zero():
    app = open_app()
    app.selectbox(key="area").set_value("084").run()  # a region levies no municipal tax
    go(app, "profile")
    tile = text(app).split("Municipal income tax</div>")[1][:80]
    assert "—" in tile


# --- can I afford it ---------------------------------------------------------------------

def test_the_mortgage_sum_matches_a_known_answer():
    # DKK 1,000,000 over 30 years at 4% a year: 4,774.15 a month.
    assert costs.monthly_payment(1_000_000, 4.0, 30) == pytest.approx(4774.15, abs=0.01)
    assert costs.monthly_payment(360_000, 0.0, 30) == pytest.approx(1000)


def test_the_dearest_affordable_home_costs_exactly_the_share_chosen():
    price = costs.affordable_price(50_000, 4.0, 30, 5)
    assert costs.monthly_payment(price * 0.95, 4.0, 30) == pytest.approx(15_000)


def test_the_page_shows_the_sum_for_the_chosen_home():
    data = load()
    price = data.latest["0111"].price_per_m2["370"] * 100
    rate = round(costs.latest_rate(data.economy, "mortgage_average")[0] * 20) / 20
    app = open_app()
    app.selectbox(key="area").set_value("370").run()
    go(app, "afford")
    shown = {m.label: m.value for m in app.metric}
    assert shown["Price of this home, DKK"] == f"{price:,.0f}"
    assert shown["Loan payment a month, DKK"] == f"{costs.monthly_payment(price * 0.95, rate, 30):,.0f}"


def test_the_button_takes_you_to_the_map_with_your_budget():
    app = open_app("afford")
    app.button[[b.label for b in app.button].index("Show these municipalities on the map")].click().run()
    assert app.session_state["view"] == "find"
    assert app.slider(key="budget").value < 15


def test_the_income_is_never_put_in_the_address():
    source = Path(costs.__file__).read_text()
    field = source[source.index("st.number_input("):source.index('help=t("Used only')]
    assert "bind" not in field


def test_what_prices_did_since_you_bought_allows_for_inflation():
    data = load()
    then, now, general = costs.since(data, "101", "0111", 2015)
    assert general > 1
    assert (now / then / general - 1) < (now / then - 1)


# --- economy and map ----------------------------------------------------------------------

def test_todays_money_equals_the_price_paid_today():
    frame = outlook.real_prices(load(), "0111")
    assert frame.today.iloc[-1] == pytest.approx(frame.paid.iloc[-1])
    assert frame.today.iloc[0] > frame.paid.iloc[0]


def test_the_map_has_every_municipality_the_right_way_round():
    """Wound the wrong way, one outline is painted over the whole map."""
    shapes = json.loads(views.GEO.read_text(encoding="utf-8"))["features"]
    assert sorted(s["id"] for s in shapes) == sorted(load().towns)
    for shape in shapes:
        polygons = shape["geometry"]["coordinates"]
        if shape["geometry"]["type"] == "Polygon":
            polygons = [polygons]
        for polygon in polygons:
            ring = polygon[0]
            turn = sum((b[0] - a[0]) * (b[1] + a[1]) for a, b in zip(ring, ring[1:] + ring[:1]))
            assert turn >= 0, shape["properties"]["name"]


def test_the_sources_view_names_every_table():
    page = text(open_app("sources"))
    for table in {*context.TABLES, "EJ56", "EJEN77", "BM010", "OpenStreetMap"}:
        assert table in page, table


def test_funen_can_be_chosen_on_its_own():
    frame = finder.table(load(), "0111", 100)
    keep, _ = finder.matches(frame, ["funen"], 15.0, 40, 150, 0)
    names = set(frame[keep].name)
    assert len(names) == 10 and {"Odense", "Svendborg", "Ærø"} <= names


@pytest.mark.parametrize("view", list(views.VIEWS))
@pytest.mark.parametrize("area", ["101", "461"])
def test_no_view_prints_an_unfilled_placeholder(view, area):
    """A string that lost its f once printed "{len(data.towns)}" to the reader."""
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    go(app, view)
    words = [e.value for group in (app.markdown, app.caption, app.info, app.warning, app.success,
                                   app.error) for e in group if not e.value.startswith("<style")]
    for text_ in words:
        assert not re.search(r"\{[a-z_]+[\w.\[\]()'\"]*(:[^{}]*)?\}", text_), (view, text_[:200])


# --- taxes -------------------------------------------------------------------------------

def test_the_tax_page_shows_the_newest_rates_of_the_chosen_municipality():
    data = load()
    year = int(data.taxes.year.max())
    app = open_app()
    app.selectbox(key="area").set_value("461").run()  # Odense
    go(app, "tax")
    shown = {m.label: m.value for m in app.metric}
    rate = taxes.history(data, "461", "land")[year]
    assert shown[f"Land tax {year}"] == f"{rate:.1f} per 1,000"


def test_a_wider_area_says_it_has_no_rate_and_still_lists_everyone():
    app = open_app()
    app.selectbox(key="area").set_value("07").run()
    go(app, "tax")
    assert "Pick a municipality" in app.info[0].value
    assert not any(m.label.startswith(("Land tax 2", "Municipal income tax", "Church tax"))
                   for m in app.metric)
    # The page's own table lists every municipality (a chart's table is another dataframe).
    assert any(len(d.value) == len(load().towns) for d in app.dataframe)


def test_the_tax_table_has_every_municipality_cheapest_first():
    table = taxes.every_municipality(load())
    assert len(table) == len(load().towns)
    assert table["Land tax"].is_monotonic_increasing
    assert table[["Land tax", "Municipal income tax %", "Church tax %"]].notna().all().all()


# --- buying: costs, taxes on one home, checklist -------------------------------------------

def test_the_cash_to_buy_adds_the_fees_to_the_down_payment():
    data = load()
    price = data.latest["0111"].price_per_m2["461"] * 100
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    go(app, "afford")
    shown = {m.label: m.value for m in app.metric}
    cash = price * 0.05 + rules.deed_fee(price) + rules.mortgage_fee(price * 0.95)
    assert shown["Cash to buy, DKK"] == f"{cash:,.0f}"


def test_the_property_tax_calculator_uses_the_municipality_chosen():
    data = load()
    rate = taxes.history(data, "461", "land")[int(data.taxes.year.max())]
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    go(app, "tax")
    app.number_input(key="valuation").set_value(3_000_000).run()
    app.number_input(key="land_value").set_value(1_000_000).run()
    shown = {m.label: m.value for m in app.metric}
    assert shown["Property value tax a year, DKK"] == "12,240"
    assert shown["Land tax a year, DKK"] == f"{rules.land_tax(1_000_000, rate):,.0f}"


def test_without_a_municipality_there_is_no_land_tax_to_show():
    app = open_app()
    app.selectbox(key="area").set_value("07").run()
    go(app, "tax")
    shown = {m.label: m.value for m in app.metric}
    assert shown["Land tax a year, DKK"] == "—" and shown["Both, a year, DKK"] == "—"


def test_ticking_a_step_counts_and_survives_a_change_of_view():
    app = open_app("buy")
    app.checkbox(key="done_condition").check().run()
    app.checkbox(key="done_approval").check().run()
    go(app, "price")
    go(app, "buy")
    assert app.checkbox(key="done_condition").value and app.checkbox(key="done_approval").value


def test_the_saved_checklist_shows_what_is_done():
    words = checklist.as_text({"done_energy"})
    assert "[x] Energy label" in words and "[ ] Condition report" in words
    for _, tools in checklist.LOOK_UP:
        for _, url in tools:
            assert url in words


def test_every_source_is_listed_with_when_it_last_released():
    page = sources.freshness(load().releases, dt.date.today())
    for table in context.TABLES:
        assert table in page, table


# --- nature and flood risk ------------------------------------------------------------------

def test_every_municipality_has_every_nature_figure_and_a_map():
    data = load()
    figures = pd.read_csv(context.ENVIRONMENT, dtype={"area_code": str})
    for key in ("natura", "preserved", "bathing", "sea_flood", "pm25"):
        assert set(data.towns) <= set(figures.area_code[figures.indicator == key]), key
    for code in data.towns:
        found = json.loads((nature.LAYERS / f"{code}.json").read_text(encoding="utf-8"))
        assert found["type"] == "FeatureCollection", code
        assert {f["properties"]["layer"] for f in found["features"]} <= set(nature.CHOICES), code


def test_the_flood_card_shows_the_published_figure():
    data = load()
    app = open_app()
    app.selectbox(key="area").set_value("155").run()
    go(app, "nature")
    shown = {m.label: m.value for m in app.metric}
    assert shown["Land in the 2150 flood zone"] == f"{data.facts.at['155', 'sea_flood']:.1f}%"
    assert not app.exception


def test_a_wider_area_has_figures_and_asks_for_a_municipality_for_the_map():
    app = open_app()
    app.selectbox(key="area").set_value("07").run()
    go(app, "nature")
    assert not app.exception
    assert "Pick a municipality" in app.info[0].value
    assert {m.label: m.value for m in app.metric}["Land in the 2150 flood zone"] != "—"


def test_the_map_is_framed_around_the_municipality_even_far_to_the_east():
    centre, zoom = nature.frame_of(nature.outline("400", 0)["geometry"])
    assert 14.6 < centre["lon"] < 15.2 and 54.9 < centre["lat"] < 55.4
    assert 7 < zoom < 12


def test_the_flood_limit_removes_the_most_exposed():
    data = load()
    frame = finder.table(data, "0111", 100)
    keep, _ = finder.matches(frame, [], 15.0, 40, 150, 0, 25)
    assert "155" not in set(frame.index[keep])
    assert (frame.sea_flood[keep] <= 25).all()


# --- found by a fresh review before publishing -----------------------------------------------

def words(app) -> str:
    """Everything written on the page."""
    kinds = (app.markdown, app.caption, app.info, app.success, app.warning, app.error)
    return "\n".join(str(e.value) for kind in kinds for e in kind)


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()


@pytest.mark.parametrize("income", [38_000, 50_000, 91_000])
def test_the_map_shows_as_many_municipalities_as_the_affordability_page_counted(income):
    app = open_app("afford")
    app.number_input(key="pay").set_value(income).run()
    promised = re.search(r"\*\*(\d+) of \d+ municipalities\*\*", words(app)).group(1)
    press(app, "Show these municipalities on the map")
    found = re.search(r"\*\*(\d+) of \d+ municipalities\*\* match", words(app)).group(1)
    assert found == promised


def test_a_filter_left_over_from_before_does_not_change_that_count():
    app = open_app("find")
    app.slider(key="safe").set_value(40).run()
    go(app, "afford")
    promised = re.search(r"\*\*(\d+) of \d+ municipalities\*\*", words(app)).group(1)
    press(app, "Show these municipalities on the map")
    assert re.search(r"\*\*(\d+) of \d+ municipalities\*\* match", words(app)).group(1) == promised


def test_reset_puts_the_loan_figures_back():
    app = open_app("afford")
    start = {k: app.slider(key=k).value for k in ("down", "rate", "years", "size")}
    for key, other in (("down", 20), ("rate", 6.0), ("years", 20), ("size", 140)):
        app.slider(key=key).set_value(other).run()
    app.number_input(key="pay").set_value(90_000).run()
    press(app, "Reset all choices")
    assert {k: app.slider(key=k).value for k in start} == start
    assert app.number_input(key="pay").value == costs.DEFAULT_INCOME


def test_an_income_nobody_typed_is_called_an_example():
    app = open_app("afford")
    verdict = lambda: " ".join(e.value for kind in (app.success, app.warning, app.error) for e in kind)
    assert "example income" in verdict()
    app.number_input(key="pay").set_value(64_000).run()
    assert "example income" not in verdict() and "your income" in verdict()


def test_the_part_of_the_loan_a_bank_must_lend_is_pointed_out():
    app = open_app("afford")
    assert "a bank" in words(app) and "each extra point" in words(app)
    app.slider(key="down").set_value(20).run()
    assert "each extra point" not in words(app)


def test_map_figures_are_not_credited_to_statistics_denmark():
    app = open_app("profile")
    assert "All figures: Statistics Denmark" not in words(app)
    assert "Danmarks Miljøportal" in words(app)
    go(app, "find")
    app.selectbox(key="shade").set_value("sea_flood").run()
    assert "State draft sea-flood maps" in words(app)


def test_the_sources_page_does_not_say_flooding_is_not_covered():
    app = open_app("sources")
    assert "worth checking for a particular address:** flood risk" not in words(app)


def test_a_price_resting_on_few_sales_says_so():
    data = load()
    latest = data.latest["2103"]
    few = latest[(latest.sales < 20) & latest.price_per_m2.notna() & latest.change_1y.notna()]
    code = next(c for c in few.index if c in data.towns)
    app = open_app()
    app.selectbox(key="area").set_value(code).run()
    app.radio(key="type").set_value("2103").run()
    assert f"Only {few.sales[code]:.0f} " in words(app)


@pytest.mark.parametrize("after_a_visit_to_the_finder", [False, True])
def test_the_link_after_show_them_on_the_map_keeps_the_budget(after_a_visit_to_the_finder):
    app = open_app("find" if after_a_visit_to_the_finder else "afford")
    if after_a_visit_to_the_finder:
        go(app, "afford")
    press(app, "Show these municipalities on the map")
    budget = app.slider(key="budget").value
    assert float(np.ravel(app.query_params["budget"])[0]) == budget


def test_the_key_above_the_list_keeps_the_currency_in_capitals():
    app = open_app("find")
    assert "price per m², DKK" in words(app) and "dkk" not in words(app)


@pytest.mark.parametrize("view", ["price", "sources"])
def test_the_square_metre_prices_are_credited_the_way_finans_danmark_asks(view):
    """Their FAQ, question 20: naming "Boligmarkedsstatistikken" as the source is sufficient."""
    assert "Finans Danmark, Boligmarkedsstatistikken" in words(open_app(view))


def test_the_header_gives_the_newest_release_of_any_publisher_not_one_tables():
    """"Data updated" showed the date of the house-price table while Finans Danmark had released since."""
    sources = json.loads((housing.GOLD / "sources.json").read_text(encoding="utf-8"))
    stamps = [v for v in sources["table_updated"].values() if "T" in v] + [sources["finans_danmark_released"]]
    newest = i18n.day(max(stamps))
    app = open_app()
    header = next(m.value for m in app.markdown if '<div class="hero' in m.value)
    assert f"Data updated {newest}<" in header


def test_the_slim_header_spells_out_what_the_letters_stand_for():
    app = open_app("sdg")
    header = next(m.value for m in app.markdown if '<div class="hero compact"' in m.value)
    for name in ("Social", "Environmental", "Economic"):
        assert f"{name}</span>" in header, name


def test_the_header_says_how_far_back_prices_go_not_only_the_other_trends():
    """"Trends since 2016" read as if nothing earlier were held; the prices start in 1992."""
    first = int(load().m2.year.min())
    assert first < context.HISTORY_FIRST
    app = open_app()
    header = next(m.value for m in app.markdown if '<div class="hero' in m.value)
    assert f"Prices since {first}<" in header
    assert f"Other trends since {context.HISTORY_FIRST}<" in header
