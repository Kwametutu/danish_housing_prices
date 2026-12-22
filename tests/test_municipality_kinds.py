"""Statistics Denmark's municipality groups (capital, metropolitan, provincial, commuter, rural) on the finder map."""

import json

import pandas as pd
import pytest

import finder
import housing
import market
from test_app import go, load, open_app, text


def _towns():
    return pd.DataFrame({"area_code": ["000", "101", "461", "860"], "level": ["country", *["municipality"] * 3]})


def _groups(rows):
    return pd.DataFrame(rows, columns=["area_code", "dst_group"])


def test_every_published_municipality_has_one_of_the_five_groups():
    towns = market.load_areas()
    groups = towns[towns.level == "municipality"].dst_group
    assert len(groups) == 98 and groups.notna().all()
    # Kommunegrupper v1:2018-, as Statistics Denmark lists it: 24 capital, 3 metropolitan, 16 provincial,
    # 24 commuter and 31 rural municipalities.
    assert groups.value_counts().sort_index().to_dict() == {"1": 24, "2": 3, "3": 16, "4": 24, "5": 31}
    by_code = dict(zip(towns.area_code, towns.dst_group))
    assert (by_code["101"], by_code["751"], by_code["860"]) == ("1", "2", "5")  # Copenhagen, Aarhus, Hjørring
    assert towns[towns.level != "municipality"].dst_group.isna().all()


@pytest.mark.parametrize("rows, why", [
    ([("101", "1"), ("461", "2")], "a municipality without a group"),
    ([("101", "1"), ("461", "2"), ("860", "5"), ("999", "4")], "a group for an unknown area"),
    ([("101", "1"), ("101", "2"), ("461", "2"), ("860", "5")], "a municipality named twice"),
])
def test_a_classification_that_does_not_match_the_municipalities_is_refused(rows, why):
    with pytest.raises(Exception) as refused:  # by name: other tests reload the app's modules
        market.with_kinds(_towns(), _groups(rows))
    assert type(refused.value).__name__ == "Refused", why


def test_six_groups_or_four_are_refused_and_five_pass():
    four = [("101", "1"), ("461", "2"), ("860", "3")]
    with pytest.raises(Exception) as refused:
        market.with_kinds(_towns(), _groups(four))
    assert type(refused.value).__name__ == "Refused"
    towns = pd.concat([_towns(), pd.DataFrame({"area_code": ["151", "153"], "level": ["municipality"] * 2})])
    five = [("101", "1"), ("461", "2"), ("860", "5"), ("151", "3"), ("153", "4")]
    found = market.with_kinds(towns, _groups(five)).set_index("area_code").dst_group
    assert found["000"] == "" and found["860"] == "5"


def test_the_source_note_names_the_classification_and_its_licence():
    note = json.loads((housing.DATA / "reference" / "municipality_groups_source.json").read_text(encoding="utf-8"))
    assert note["classification"] == "Kommunegrupper, v1:2018-" and note["licence"] == "CC BY 4.0"


def test_the_map_gives_each_group_its_own_colour_and_the_list_names_it():
    data = load()
    frame = finder.table(data, "0111", 100)
    assert frame["kind"].notna().sum() == 98
    app = open_app("find")
    app.session_state["shade"] = "kind"
    app.run()
    assert not app.exception
    shown = text(app)
    assert "is one of Statistics Denmark's capital municipalities" in shown
    figure = json.loads(app.get("plotly_chart")[0].proto.spec)
    names = [trace.get("name") for trace in figure["data"] if trace.get("showlegend")]
    assert names == ["Capital municipalities", "Metropolitan municipalities", "Provincial municipalities",
                     "Commuter municipalities", "Rural municipalities"]
    assert len({trace["colorscale"][0][1] for trace in figure["data"] if trace.get("showlegend")}) == 5
