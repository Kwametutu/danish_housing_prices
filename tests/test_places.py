"""The place lists: postcodes, parishes and towns, each in one municipality."""

import json

import pandas as pd
import pytest

import housing
import places
from weather import Bad

MUNICIPALITIES = {"101", "147", "167"}


def values(*texts: str) -> str:
    return json.dumps({"variables": [{"values": [{"id": str(i), "text": t} for i, t in enumerate(texts)]}]})


POSTNR = values("Total", "101 København - 2700 Brønshøj", "101 København - 2720 Vanløse", "147 Frederiksberg - 2720 Vanløse",
                "167 Hvidovre - 2650 Hvidovre", "101 København - 9999 Ukendt")
RESIDENTS = "PNR20;TID;INDHOLD\n0001;2026;100\n1012700;2026;50\n1012720;2026;80\n1472720;2026;2\n1672650;2026;60\n1472000;2026;1000\n1019999;2026;5\n"
SOGN = values("7068 Brønshøj (København Municipality)", "7099 Vanløse (København Municipality, Frederiksberg)",
              "0000 Without placeable address", "9999 Without permanent residence")
BY = values("101-00101 Københavns Municipality", "101-01100 København (part of Greater Copenhagen Region)",
            "101-99999 Rural areas", "167-12345 Hvidovre", "101-22222 Brønshøj")


def test_many_places_lie_in_one_municipality():
    found = places.shape(POSTNR, RESIDENTS, SOGN, BY, MUNICIPALITIES)
    lies = {(r.place, r.kind, r.postcode): r.area_code for r in found.itertuples()}
    assert lies[("Brønshøj", "postcode", "2700")] == "101"
    assert lies[("Brønshøj", "parish and town", "")] == "101"
    assert lies[("Vanløse", "parish", "")] == "101"
    assert lies[("Hvidovre", "town", "")] == "167"


def test_a_sliver_of_a_postcode_across_a_border_is_not_a_place_there():
    found = places.shape(POSTNR, RESIDENTS, SOGN, BY, MUNICIPALITIES)
    assert ("Vanløse", "postcode", "2720", "147") not in set(map(tuple, found[["place", "kind", "postcode", "area_code"]].values))


def test_names_that_are_not_places_are_left_out():
    found = places.shape(POSTNR, RESIDENTS, SOGN, BY, MUNICIPALITIES)
    assert not found.place.str.contains("Municipality|Rural|Without|Total|Ukendt|part of").any()


def test_a_parish_across_a_border_belongs_to_the_first_municipality_named():
    found = places.shape(POSTNR, RESIDENTS, SOGN, BY, MUNICIPALITIES)
    assert found[found.place == "Vanløse"].query("kind == 'parish'").area_code.tolist() == ["101"]


def test_the_check_refuses_a_place_in_an_unknown_municipality_and_a_missing_kind():
    found = places.shape(POSTNR, RESIDENTS, SOGN, BY, MUNICIPALITIES)
    with pytest.raises(Bad, match="no place lies in"):
        places.check(found, MUNICIPALITIES)  # the sample reaches only some municipalities
    odd = found.copy()
    odd.loc[0, "area_code"] = "999"
    with pytest.raises(Bad, match="unknown municipalities"):
        places.check(odd, MUNICIPALITIES | {"147"})
    with pytest.raises(Bad, match="kind"):
        places.check(found[found.kind != "town"], {"101", "167"})


def test_the_real_lists_put_brønshøj_in_copenhagen_and_reach_every_municipality():
    data = pd.read_csv(housing.GOLD / places.DIM, dtype=str, keep_default_na=False)
    muns = set(pd.read_csv(housing.GOLD / "dim_municipality.csv", dtype=str).query("level == 'municipality'").area_code)
    assert set(data.area_code) == muns
    brønshøj = data[data.place == "Brønshøj"]
    assert set(brønshøj.area_code) == {"101"}
    assert {"postcode", "parish"} <= set(brønshøj.kind)
