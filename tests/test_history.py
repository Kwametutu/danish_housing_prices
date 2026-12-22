"""The year-by-year history: worked out by hand, held to the published figures, and guarded."""

import pandas as pd
import pytest

import checks
import context
import history
import housing
import pipeline
import trends
from test_app import go, load, open_app, text
from test_pipeline import REAL, Fake


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    root = tmp_path_factory.mktemp("history")
    pipeline.run(root, Fake())
    return root


def table(root) -> pd.DataFrame:
    return pd.read_csv(root / "gold" / history.FACT, dtype={"area_code": str})


def one(frame, area, key, year) -> float:
    return frame[(frame.area_code == area) & (frame.indicator == key) & (frame.year == year)].value.iloc[0]


def raw(name) -> pd.DataFrame:
    return context._read(REAL, context.HISTORY_PREFIX + name)


def test_population_and_a_share_match_the_publisher_files(published):
    found = table(published)
    ages = raw("folk1a_ages.csv")
    town = ages[(ages["OMRÅDE"] == "101") & (ages.TID == "2020K4")]
    people = town[town.ALDER == "IALT"].value.iloc[0]
    assert one(found, "101", "population", 2020) == people
    years = pd.to_numeric(town.ALDER, errors="coerce")
    assert one(found, "101", "over_65", 2020) == pytest.approx(town[years >= 65].value.sum() / people * 100, abs=0.001)


def test_a_yearly_crime_rate_is_four_quarters_over_that_years_residents(published):
    found = table(published)
    crime, ages = raw("straf11.csv"), raw("folk1a_ages.csv")
    quarters = crime[(crime["OMRÅDE"] == "101") & (crime.OVERTRÆD == "TOT") & crime.TID.str.startswith("2024")]
    assert len(quarters) == 4
    people = ages[(ages["OMRÅDE"] == "101") & (ages.TID == "2024K4") & (ages.ALDER == "IALT")].value.iloc[0]
    assert one(found, "101", "crime", 2024) == pytest.approx(quarters.value.sum() / people * 1000, abs=0.001)


def test_a_year_with_only_part_of_its_months_or_quarters_is_left_out(published):
    found = table(published)
    unemployment = found[found.indicator == "unemployment"]
    months = raw("aup01.csv").groupby(raw("aup01.csv").TID.str[:4]).TID.nunique()
    assert set(unemployment.year) == {int(y) for y in months[months == 12].index if int(y) >= context.HISTORY_FIRST}
    quarters = raw("bygv33.csv").groupby(raw("bygv33.csv").TID.str[:4]).TID.nunique()
    assert found[found.indicator == "new_homes"].year.max() == int(quarters[quarters == 4].index.max())


def test_sports_facilities_have_no_history_because_their_categories_change(published):
    assert "sports" not in set(table(published).indicator)


def test_every_measure_is_known_and_none_is_before_the_first_year(published):
    found = table(published)
    assert set(found.indicator) <= set(context.BY_KEY)
    assert found.year.min() >= context.HISTORY_FIRST
    assert len(set(found.indicator)) >= 30


def test_the_newest_year_is_the_figure_on_the_page(published):
    found = table(published)
    page = pd.read_csv(published / "gold/fact_area_indicators.csv", dtype={"area_code": str, "period": str})
    income = page[page.indicator == "income"]
    for area in ("101", "306", "000"):
        assert one(found, area, "income", int(income.period.iloc[0])) == income[income.area_code == area].value.iloc[0]


def faulty(published, change):
    found, page = table(published), pd.read_csv(published / "gold/fact_area_indicators.csv",
                                                  dtype={"area_code": str, "period": str})
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    return change(found.copy()), page, set(towns.area_code[towns.level == "municipality"])


def test_the_history_that_is_whole_passes(published):
    history.check(*faulty(published, lambda f: f))


@pytest.mark.parametrize("change, match", [
    (lambda f: f.assign(value=f.value.where(f.indicator != "income", f.value * 3)), "income"),
    (lambda f: pd.concat([f, f.iloc[:1]]), "twice"),
    (lambda f: f.assign(indicator=f.indicator.replace("income", "wages")), "unknown measure"),
    (lambda f: f[~((f.indicator == "commute") & (f.year > f.year.min() + 1))], "only 2 years"),
    (lambda f: f[~((f.indicator == "population") & (f.year == f[f.indicator == "population"].year.max()))], "before the published"),
    (lambda f: f[~((f.indicator == "crime") & (f.area_code.str[0] != "1"))], "municipalities"),
    (lambda f: f.assign(value=f.value.where(f.indicator != "crime", -5)), "outside"),
])
def test_each_planted_fault_is_refused(published, change, match):
    with pytest.raises(context.Bad, match=match):
        history.check(*faulty(published, change))


def test_a_published_year_may_not_vanish_or_be_rewritten(published):
    held = table(published)
    with pytest.raises(context.Bad, match="now missing"):
        history.compare(held, held[held.index != 5])
    rewritten = held.assign(value=held.value.where(held.indicator != "income", held.value * 1.5))
    with pytest.raises(context.Bad, match="more than half"):
        history.compare(held, rewritten)
    assert len(history.compare(held, rewritten, accept=True)) > 0
    one_year = held.copy()
    one_year.loc[(one_year.indicator == "income") & (one_year.area_code == "101") & (one_year.year == 2016), "value"] += 100
    revised = history.compare(held, one_year)
    assert len(revised) == 1 and revised.measure.iloc[0] == "income"


def test_a_delivery_that_is_short_of_a_quarter_is_not_published(tmp_path):
    files = dict(REAL)
    crime = files["history_straf11.csv"].splitlines()
    header, rows = crime[0], crime[1:]
    newest = max(r.split(";")[2] for r in rows)
    files["history_straf11.csv"] = "\n".join([header, *[r for r in rows if r.split(";")[2] != newest]]) + "\n"
    with pytest.raises(checks.Refused, match="history_straf11"):
        pipeline.run(tmp_path, Fake(files))


def test_a_rebuild_gives_the_same_bytes(published, tmp_path):
    pipeline.run(tmp_path, Fake())
    assert (tmp_path / "gold" / history.FACT).read_bytes() == (published / "gold" / history.FACT).read_bytes()


# --- the page -------------------------------------------------------------------------------

def test_change_is_in_points_for_a_share_and_per_cent_otherwise():
    assert trends.change(20.0, 23.2, "% of homes") == "+3.2 percentage points"
    assert trends.change(200.0, 250.0, "DKK a year") == "+25%"
    assert trends.change(0.0, 5.0, "DKK a year") == "0 to 5 DKK a year"
    # From a base near zero or across zero a per cent is no size: give the two figures.
    assert trends.change(-0.1, 4.6, "per 1,000") == "-0.1 to 4.6 per 1,000"
    assert trends.change(7.0, 59.0, "days") == "7 to 59 days"
    assert trends.change(100.0, 115.0, "days") == "+15%"
    assert trends.change(25.5, 25.5, "% of income") == "no change"
    assert trends.change(25.5, 25.5, "DKK") == "no change"
    assert list(trends.indexed(pd.Series([50, 55, 60]))) == pytest.approx([100, 110, 120])


def profile(area="306", other=None):
    app = open_app()
    app.selectbox(key="area").set_value(area).run()
    if other:
        app.multiselect(key="vs").set_value([other]).run()
    return go(app, "profile")


def shown(app) -> str:
    return text(app) + "\n" + "\n".join(c.value for c in app.caption)


def test_the_page_draws_the_area_against_denmark_with_the_change_in_words():
    app = profile()
    both = shown(app)
    assert "How it has changed, year by year" in both
    assert "Average disposable income** in Odsherred: from " in both
    assert "Denmark over the same years:" in both
    assert "Statistics Denmark" in both


def choose(app, key, area="306"):
    """Pick a subject, then a measure under it, as a reader does: two runs."""
    i = context.BY_KEY[key]
    listed = trends.available(load(), area)
    domains = list(dict.fromkeys(m.domain for m in listed))
    app.session_state[trends.subject_key(domains)] = context.DOMAINS[i.domain]
    app.run()
    app.session_state[trends.measure_key(i.domain)] = i.label
    app.run()


def test_every_subject_and_a_few_special_measures_draw():
    app = profile()
    now = pd.read_csv(housing.GOLD / history.FACT, dtype={"area_code": str})
    for key in ("population", "detached_homes", "land_tax", "road_injuries", "temperature",
                "crime", "electric_cars", "unemployment"):
        i = context.BY_KEY[key]
        choose(app, key)
        assert not app.exception, key
        assert i.label in shown(app), key
    assert set(now.indicator) >= {"population", "detached_homes"}


def test_a_comparison_area_is_drawn_and_named():
    app = profile("306", other="101")
    assert any("Copenhagen" in c.proto.spec for c in app.get("plotly_chart"))


def test_the_chart_does_not_join_the_years_the_register_leaves_out():
    app = profile()
    choose(app, "detached_homes")
    specs = " ".join(c.proto.spec for c in app.get("plotly_chart"))
    assert '"connectgaps":false' in specs.replace(" ", "")
    assert "2021 and 2022" in shown(app)


# --- the line on each card -------------------------------------------------------------------

def test_a_card_line_leaves_a_gap_where_years_are_missing_and_marks_the_last_year():
    import theme
    drawn = theme.spark([2016, 2017, 2020, 2021], [1, 2, 3, 4], "#257de0", "x")
    assert drawn.count("<polyline") == 2 and "left:100.0%" in drawn
    flat = theme.spark([2016, 2017, 2018], [5, 5, 5], "#257de0", "x")
    assert "12.0" in flat and "nan" not in flat.lower()


def test_each_card_says_in_words_how_far_it_moved_and_how_far_denmark_did():
    now = pd.read_csv(housing.GOLD / history.FACT, dtype={"area_code": str})
    income = now[(now.indicator == "income") & (now.area_code == "306")].sort_values("year")
    rise = (income.value.iloc[-1] / income.value.iloc[0] - 1) * 100
    shown = everything_on_profile()
    assert f"{income.year.iloc[0]} to {income.year.iloc[-1]}: {rise:+.0f}% (Denmark +" in shown
    assert 'class="spark"' in shown


def everything_on_profile() -> str:
    return text(profile())


# --- the windows start at the first period and are checked period by period ----------------

def frame_of(periods):
    return pd.DataFrame({"TID": periods, "INDHOLD": ["1"] * len(periods)})


def test_a_window_from_the_first_period_may_grow_but_not_lose_its_start_or_a_period():
    ok = ["2016", "2017", "2018", "2019"]
    context._check_periods(frame_of(ok), "x", [">=2016"])
    context._check_periods(frame_of(ok + ["2020"]), "x", [">=2016"])  # a new year arrives: fine
    for broken in (ok[1:], ["2016", "2018", "2019"]):                  # the start slid, a hole
        with pytest.raises(context.Bad):
            context._check_periods(frame_of(broken), "x", [">=2016"])
    quarters = [f"{y}K{q}" for y in (2016, 2017) for q in (1, 2, 3, 4)] + ["2018K1"]
    context._check_periods(frame_of(quarters), "x", [">=2016K1"])
    with pytest.raises(context.Bad):
        context._check_periods(frame_of([q for q in quarters if q != "2017K2"]), "x", [">=2016K1"])
    months = [f"2017M{m:02d}" for m in range(7, 13)] + ["2018M01"]
    context._check_periods(frame_of(months), "x", [">=2017M07"])
    with pytest.raises(context.Bad):
        context._check_periods(frame_of([m for m in months if m != "2017M09"]), "x", [">=2017M07"])


def test_the_population_years_are_every_fourth_quarter_with_none_missing():
    years = [f"{y}K4" for y in range(2016, 2027)]
    context._check_periods(frame_of(years), "x", [context.EVERY_K4])
    context._check_periods(frame_of(years + ["2027K4"]), "x", [context.EVERY_K4])
    with pytest.raises(context.Bad, match="2020K4"):
        context._check_periods(frame_of([y for y in years if y != "2020K4"]), "x", [context.EVERY_K4])


def test_an_explicit_list_of_periods_must_come_back_whole():
    with pytest.raises(context.Bad, match="2020"):
        context._check_periods(frame_of(["2019", "2021"]), "x", ["2019", "2020", "2021"])


def test_every_file_the_job_asks_for_is_in_the_committed_manifest():
    """A source added without its manifest entry is fetched once more and announced as new."""
    import json
    import extract
    held = json.loads((housing.DATA / "bronze" / "manifest.json").read_text())
    assert set(extract.requests()) <= set(held["requests"])
    assert all(held["requests"][name] == pipeline._checksum(question.encode("utf-8"))
               for name, (_, question) in extract.requests().items())


@pytest.mark.parametrize("key", ["jobs", "net_moves", "forced_sales"])
def test_a_yearly_count_per_resident_on_the_card_is_the_last_point_of_its_trend(published, key):
    """The card divided a year's count by the newest quarter's residents (2024's jobs by the end of 2026), the trend by
    that year's: the two disagreed by up to 7% for jobs (Hedensted, audit of 22 December 2026)."""
    found = table(published)
    page = pd.read_csv(published / "gold/fact_area_indicators.csv", dtype={"area_code": str, "period": str})
    rows = page[page.indicator == key].set_index("area_code")
    year = int(str(rows.period.iloc[0])[:4])
    for area in [a for a in ("101", "161", "492", "000") if a in rows.index]:  # moves within Denmark net to nothing
        assert rows.value[area] == pytest.approx(one(found, area, key, year), abs=0.002), area


def test_denmark_counts_only_offences_placed_in_a_municipality(published):
    """StatBank's national total holds about one offence in ten booked to no municipality ("998"), which made Denmark's
    rate 68 per 1,000 beside municipalities that together have 61 (audit of 22 December 2026)."""
    page = pd.read_csv(published / "gold/fact_area_indicators.csv", dtype={"area_code": str, "period": str})
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    places = sorted(towns.area_code[towns.level == "municipality"])
    people = page[page.indicator == "population"].set_index("area_code").value
    found = table(published)
    latest = found[found.indicator == "crime"].year.max()
    for key in ("crime", "burglary"):
        rate = page[page.indicator == key].set_index("area_code").value
        pooled = (rate[places] * people[places]).sum() / people[places].sum()
        assert rate["000"] == pytest.approx(pooled, rel=0.002), key
        yearly = found[(found.indicator == key) & (found.year == latest)].set_index("area_code").value
        population = found[(found.indicator == "population") & (found.year == latest)].set_index("area_code").value
        assert yearly["000"] == pytest.approx(
            (yearly[places] * population[places]).sum() / population[places].sum(), rel=0.002), key
