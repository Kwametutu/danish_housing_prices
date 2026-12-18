"""Figures by parish: what each share is taken of, and what is added up for a whole municipality."""

import json

import pandas as pd
import pytest

import housing
import parishes
from weather import Bad


def values(*texts: str) -> str:
    return json.dumps({"variables": [{"values": [{"id": t.split()[0], "text": t} for t in texts]}]})


def csv(header: str, *rows: str) -> str:
    return "﻿" + "\n".join([header, *rows]) + "\n"


POSTNR = values("x 101 København - 2700 Brønshøj", "y 167 Hvidovre - 2650 Hvidovre")
POSTNR = json.dumps({"variables": [{"values": [{"id": "1012700", "text": "101 København - 2700 Brønshøj"},
                                              {"id": "1672650", "text": "167 Hvidovre - 2650 Hvidovre"}]}]})
SOGN = values("7068 Brønshøj (København Municipality)", "7058 Vanløse (København Municipality)",
              "7200 Risbjerg (Hvidovre Municipality)", "0000 Without placeable address")
RAW = {
    "parish_population.csv": csv("SOGN;TID;INDHOLD", "7068;2025;1000", "7058;2025;500", "7200;2025;200",
                                 "0000;2025;9"),
    "parish_age.csv": csv("SOGN;KØN;TID;INDHOLD", "7068;TOT;2025;40.0", "7058;TOT;2025;37.0", "7200;TOT;2025;..",
                          "0000;TOT;2025;30.0"),
    # Employed, unemployed, outside the labour force, not stated.
    "parish_work.csv": csv("SOGN;SOCIO;TID;INDHOLD", "7068;001;2025;600", "7068;002;2025;50", "7068;003;2025;150",
                           "7068;004;2025;10", "7058;001;2025;100", "7058;002;2025;100", "7058;003;2025;200",
                           "7058;004;2025;0", "7200;001;2025;0", "7200;002;2025;0", "7200;003;2025;0",
                           "7200;004;2025;0"),
    # H10 primary ... H40-H80 are higher education, H90 is not stated.
    "parish_education.csv": csv("SOGN;UDDANNELSEF;TID;INDHOLD", "7068;H10;2025;300", "7068;H40;2025;100",
                                "7068;H70;2025;100", "7068;H90;2025;50"),
    "parish_commute.csv": csv("SOGN;PENDLING;TID;INDHOLD", "7068;10;2025;600", "7068;20;2025;200",
                              "7068;30;2025;500", "7068;40;2025;300"),
}


def built():
    return parishes.shape(RAW, SOGN, POSTNR, {"101", "167"})


def one(facts, parish, measure):
    row = facts[(facts.parish == parish) & (facts.measure == measure) & (facts.year == 2025)]
    return (row.value.iloc[0], row.base.iloc[0]) if len(row) else None


def test_each_share_is_taken_of_what_was_possible():
    dim, facts = built()
    assert dim[dim.parish == "7068"][["name", "area_code"]].values.tolist() == [["Brønshøj", "101"]]
    assert "0000" not in set(dim.parish) | set(facts.parish)
    assert one(facts, "7068", "population") == (1000, 1000)
    assert one(facts, "7068", "age") == (40.0, 1000)
    assert one(facts, "7068", "employed") == (pytest.approx(75.0), 800)      # 600 of 800 who stated it
    assert one(facts, "7068", "higher") == (pytest.approx(40.0), 500)        # 200 of 500 who stated it
    assert one(facts, "7068", "jobs") == (pytest.approx(50.0), 600)          # 300 jobs, 600 employed residents


def test_nothing_is_made_up_for_a_parish_without_a_figure():
    _, facts = built()
    assert one(facts, "7200", "age") is None          # published as ".."
    assert one(facts, "7200", "employed") is None     # nobody who stated it: no share, not 0 %
    assert one(facts, "7058", "higher") is None


def test_a_municipality_is_summed_from_its_parishes():
    dim, facts = built()
    whole = parishes.together(facts, set(dim.parish[dim.area_code == "101"]))
    assert whole.loc[("employed", 2025)].value == pytest.approx(100 * 700 / 1200)
    assert whole.loc[("population", 2025)].value == 1500
    assert whole.loc[("age", 2025)].value == pytest.approx((40 * 1000 + 37 * 500) / 1500)


def test_a_small_parish_shows_counts_but_no_share():
    assert parishes.shown(75.0, 800, "employed") == 75.0
    assert parishes.shown(75.0, parishes.MIN_BASE - 1, "employed") is None
    assert parishes.shown(120, 120, "population") == 120


def test_the_check_refuses_a_share_outside_its_range_and_a_missing_measure():
    dim, facts = built()
    with pytest.raises(Bad, match="municipalities"):
        parishes.check(dim, facts, {"101", "167", "999"}, least=1)
    odd = facts.copy()
    odd.loc[odd.measure == "employed", "value"] = 140
    with pytest.raises(Bad, match="outside"):
        parishes.check(dim, odd, {"101", "167"}, least=1)
    with pytest.raises(Bad, match="measure"):
        parishes.check(dim, facts[facts.measure != "jobs"], {"101", "167"}, least=1)


def test_the_published_parishes_reach_every_municipality_but_christiansoe():
    dim = pd.read_csv(housing.GOLD / parishes.DIM, dtype=str)
    facts = pd.read_csv(housing.GOLD / parishes.FACT, dtype={"parish": str})
    muns = set(pd.read_csv(housing.GOLD / "dim_municipality.csv", dtype=str).query("level == 'municipality'").area_code)
    parishes.check(dim, facts, muns)
    assert dim[dim.name == "Brønshøj"].area_code.tolist() == ["101"]


def test_a_parish_picked_in_the_area_list_is_the_one_the_panel_opens_with():
    from streamlit.testing.v1 import AppTest

    import views
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["view"] = "Area profile"
    app.run()
    data = views.load(views.data_version())
    key = next(k for k, e in views.place_entries(data).items() if e[:3] == ("Brønshøj", "parish", ""))
    app.selectbox(key="area").select(key).run()
    assert not app.exception
    assert app.selectbox(key="area").value == "101"
    assert app.selectbox(key="parish").value == "7068"
    assert any("Parish by parish in Copenhagen" in m.value for m in app.markdown)
    # Another municipality has its own parishes: the old choice goes.
    app.selectbox(key="area").select("167").run()
    assert not app.exception and app.selectbox(key="parish").value is None


def test_a_wider_area_has_no_parish_panel():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["view"] = "Area profile"
    app.run()
    app.selectbox(key="area").select("000").run()
    assert not app.exception
    assert not any("Parish by parish" in m.value for m in app.markdown)


def pick_bronshoj(view: str | None = None):
    from streamlit.testing.v1 import AppTest

    import views
    app = AppTest.from_file("../app.py", default_timeout=90)
    if view:
        app.query_params["view"] = view
    app.run()
    data = views.load(views.data_version())
    key = next(k for k, e in views.place_entries(data).items() if e[:3] == ("Brønshøj", "parish", ""))
    app.selectbox(key="area").select(key).run()
    assert not app.exception
    return app


def notes(app) -> list[str]:
    return [b.label for b in app.button if "parish" in b.label]


def test_a_parish_picked_on_another_page_offers_its_figures():
    app = pick_bronshoj()
    assert notes(app) == ["See the figures for Brønshøj parish"]
    next(b for b in app.button if "parish" in b.label).click().run()
    assert not app.exception
    assert app.session_state["view"] == "profile"
    assert app.selectbox(key="parish").value == "7068"
    # There already: the page says where the figures are instead of offering to go.
    assert notes(app) == []
    assert any("Brønshøj parish are at the end of this page" in c.value for c in app.caption)


def test_the_offer_goes_when_the_reader_moves_to_another_area():
    app = pick_bronshoj()
    app.selectbox(key="area").select("167").run()
    assert not app.exception and notes(app) == []
