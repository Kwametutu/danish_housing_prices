"""Climate TRACE estimates by municipality: the builder, the gold table, the guard and the chart."""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import emissions
import housing
import reference
from weather import Bad

ROOT = Path(__file__).resolve().parents[1]
TOWNS = {"101", "185"}


def builder():
    spec = importlib.util.spec_from_file_location("build_climate_trace", ROOT / "scripts/build_climate_trace.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def held(towns=TOWNS, years=emissions.TRACE.years) -> pd.DataFrame:
    return pd.DataFrame(
        [(town, year, sector, tonnes) for town in sorted(towns) for year in years
         for sector, tonnes in (("transportation", 300.0), ("buildings", 100.0), (emissions.LAND, -50.0))],
        columns=["area_code", "year", "sector", "tonnes"])


def residents(towns=TOWNS, years=emissions.TRACE.years) -> pd.DataFrame:
    return pd.DataFrame([(town, "population", year, 100.0 if town == "101" else 300.0)
                         for town in sorted(towns) for year in years], columns=["area_code", "indicator", "year", "value"])


def shape(estimates=None, people=None) -> pd.DataFrame:
    return emissions.shape(emissions.TRACE, held() if estimates is None else estimates,
                           residents() if people is None else people, TOWNS)


def test_the_figure_is_the_net_estimate_over_the_residents_of_that_year():
    one = shape().set_index(["area_code", "year"]).loc[("101", 2021)]
    assert (one.tonnes, one.residents, one.per_resident) == (350.0, 100, 3.5)
    assert (one.top_sector, one.top_share) == ("transportation", 75.0)


def test_denmark_is_the_municipalities_added_up_not_their_figures_averaged():
    whole = shape().set_index(["area_code", "year"]).loc[("000", 2024)]
    assert (whole.tonnes, whole.residents, whole.per_resident) == (700.0, 400, 1.75)


def test_a_source_with_only_a_total_names_no_largest_source_and_may_be_negative():
    totals = held().groupby(["area_code", "year"], as_index=False).tonnes.sum().assign(sector=emissions.ALL)
    facts = shape(totals.assign(tonnes=-totals.tonnes))
    assert facts.top_sector.isna().all() and (facts.per_resident < 0).all()


@pytest.mark.parametrize("fault", [
    lambda t: t[~((t.area_code == "185") & (t.year == 2023))],          # a municipality-year never arrived
    lambda t: t[t.year != 2021],                                        # a whole year
    lambda t: pd.concat([t, t.iloc[[0]]]),                              # a row twice
])
def test_an_incomplete_or_doubled_table_is_refused_never_filled_with_zero(fault):
    with pytest.raises(Bad):
        shape(fault(held()))


def test_a_municipality_without_its_residents_is_refused():
    people = residents()
    with pytest.raises(Bad):
        shape(people=people[~((people.area_code == "185") & (people.year == 2022))])


def test_a_table_on_another_scale_is_refused():
    facts = pd.concat([emissions.shape(source, held(years=source.years), residents(years=source.years), TOWNS)
                       for source in emissions.SOURCES])
    emissions.check(facts, TOWNS)
    for factor in (1000, 0.001):
        with pytest.raises(Bad):
            emissions.check(facts.assign(per_resident=facts.per_resident * factor), TOWNS)


def test_the_builder_matches_the_two_spellings_and_leaves_christianso_out():
    build = builder()
    dim = pd.DataFrame([("101", "Copenhagen", "municipality"), ("751", "Aarhus", "municipality"),
                        ("820", "Vesthimmerland", "municipality"), ("169", "Høje-Taastrup", "municipality"),
                        ("01", "City of Copenhagen", "province")], columns=["area_code", "area_name", "level"])
    areas = [{"id": i, "name": n} for i, n in (
        ("a", "København Municipality"), ("b", "Århus Municipality"), ("c", "Vesthimmerland Municipality"),
        ("d", "Høje Taastrup Municipality"), ("e", "Christiansø Municipality"))]
    assert build.match(areas, dim) == {"a": "101", "b": "751", "c": "820", "d": "169"}
    with pytest.raises(SystemExit):
        build.match(areas[1:], dim)  # Copenhagen is missing from the answer


def test_the_builder_refuses_a_year_short_of_a_month():
    build = builder()
    answer = {"totals": {"timeseries": [{"month": m} for m in range(1, 13)]},
              "sectors": {"summaries": [{"sector": "waste", "emissionsQuantity": 12.34},
                                        {"sector": "agriculture", "emissionsQuantity": 1e-9}]}}
    assert build.rows("101", 2021, answer) == [("101", 2021, "waste", 12.3)]
    answer["totals"]["timeseries"].pop()
    with pytest.raises(SystemExit):
        build.rows("101", 2021, answer)


def test_every_municipality_has_every_year_in_the_published_tables():
    facts = pd.read_csv(housing.GOLD / emissions.FACT, dtype={"area_code": str})
    dim = pd.read_csv(housing.GOLD / "dim_municipality.csv", dtype={"area_code": str})
    towns = set(dim.area_code[dim.level == "municipality"])
    assert len(towns) == 98
    for source in emissions.SOURCES:
        mine = facts[(facts.source == source.name) & facts.area_code.isin(towns)]
        assert len(mine) == 98 * len(source.years), source.name
    emissions.check(facts, towns)


@pytest.mark.parametrize("source", emissions.SOURCES, ids=lambda s: s.name)
def test_the_committed_table_is_held_before_a_push(source):
    name = f"data/reference/{source.name}.csv"
    old = pd.read_csv(ROOT / name, dtype=str)
    grams = old.assign(tonnes=pd.to_numeric(old.tonnes) * 1000)
    assert reference.figures(reference.FIGURES[name], old, grams, pd.Timestamp("2026-12-19").date())[0]
    said = json.loads((ROOT / f"data/reference/{source.name}_source.json").read_text(encoding="utf-8"))
    assert said["retrieved"] and said["licence"] == "CC BY 4.0"


def profile(area: str) -> AppTest:
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    app.session_state["view"] = "profile"
    app.run()
    app.selectbox(key="area").set_value(area).run()
    assert not app.exception
    return app


def text(app: AppTest) -> str:
    return " ".join(e.value for e in [*app.markdown, *app.caption])


def test_the_two_sources_stand_apart_each_with_its_own_credit():
    page = text(profile("101"))
    assert "KL’s climate accounts" in page and "Climate TRACE" in page
    assert page.index("KL’s climate accounts") < page.index("Estimated greenhouse gas emissions")
    assert "do not join them into one trend" in page


def test_the_kl_builder_takes_one_total_and_refuses_a_missing_or_doubled_one():
    spec = importlib.util.spec_from_file_location("build_kl_emissions", ROOT / "scripts/build_kl_emissions.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    one = {"sektor": "Samlet", "type": "Samlet CO2-udledning", "enhed": "Ton CO2e", "værdi": 1000.04}
    per_resident = dict(one, enhed="Ton CO2e/indb.", værdi=1.5)
    assert build.total(json.dumps({"data": [one, per_resident]}), "101", 2021) == 1000.0
    for data in ([per_resident], [one, one]):
        with pytest.raises(SystemExit):
            build.total(json.dumps({"data": data}), "101", 2021)


def test_a_municipality_shows_the_estimate_with_its_source_and_what_it_is_not():
    page = text(profile("185"))
    assert "Estimated greenhouse gas emissions in the municipality per resident" in page
    assert "Climate TRACE" in page and "CC BY 4.0" in page
    assert "not what residents’ households cause by what they buy" in page
    assert "Largest source in Tårnby in 2024: transport" in page  # the airport lies there


def test_a_wider_area_shows_no_estimate():
    assert "Estimated greenhouse gas emissions" not in text(profile("07"))
