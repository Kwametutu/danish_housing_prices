"""The map-based measures: how a figure is rolled up to wider areas and added to the published file."""

import pandas as pd
import pytest

import environment


def parts(**rows):
    """code -> (weight, weighted sum)."""
    return pd.DataFrame(rows, index=["weight", "total"]).T


def test_a_group_is_the_weighted_mean_of_its_members():
    found = environment.rollup(parts(a=(1, 10), b=(3, 90)), {"a": ["a"], "b": ["b"], "ab": ["a", "b"]})
    assert found["a"] == 10
    assert found["b"] == 30
    assert found["ab"] == pytest.approx(100 / 4)  # not the mean of 10 and 30


def test_a_group_with_a_member_that_has_no_figure_has_none():
    held = parts(a=(1, 10), b=(None, None))
    found = environment.rollup(held, {"a": ["a"], "b": ["b"], "ab": ["a", "b"]})
    assert found["a"] == 10
    assert "b" not in found.index and "ab" not in found.index


def test_a_scale_turns_a_share_into_per_cent():
    found = environment.rollup(parts(a=(200, 50)), {"a": ["a"]}, scale=100)
    assert found["a"] == 25


def old():
    return pd.DataFrame({
        "area_code": ["101", "147", "101", "147"],
        "indicator": ["natura", "natura", "pm25", "pm25"],
        "period": ["2026", "2026", "2024", "2024"],
        "value": [5.0, 6.0, 8.1, 8.2],
    })


def added(value=1.0):
    return pd.DataFrame({"area_code": ["101", "147"], "indicator": ["no2", "no2"],
                         "period": ["2024", "2024"], "value": [value, value + 1]})


def test_new_measures_are_added_and_the_rest_is_left_exactly_as_it_was():
    merged = environment.merge(old(), added(), owned={"no2"})
    kept = merged[merged.indicator.isin(["natura", "pm25"])].reset_index(drop=True)
    expected = old().sort_values(["indicator", "area_code"], ignore_index=True)
    pd.testing.assert_frame_equal(kept, expected)
    assert set(merged.indicator) == {"natura", "pm25", "no2"}


def test_running_it_again_replaces_its_own_figures_only():
    once = environment.merge(old(), added(1.0), owned={"no2"})
    twice = environment.merge(once, added(5.0), owned={"no2"})
    assert len(twice) == len(once)
    assert twice[twice.indicator == "no2"].value.tolist() == [5.0, 6.0]
    assert twice[twice.indicator == "pm25"].value.tolist() == [8.1, 8.2]


def test_a_figure_it_does_not_own_is_never_overwritten():
    clash = added().assign(indicator="pm25")
    with pytest.raises(ValueError, match="pm25"):
        environment.merge(old(), clash, owned={"no2"})


def test_a_missing_value_is_not_written():
    gap = added().assign(value=[1.0, float("nan")])
    with pytest.raises(ValueError, match="missing"):
        environment.merge(old(), gap, owned={"no2"})


def test_wider_areas_are_made_only_of_municipalities_we_have():
    dim = pd.DataFrame({"area_code": ["084", "083"],
                        "municipalities": ["Alpha, Beta", "Alpha, Christiansø"]})
    by_name = {"Alpha": "1", "Beta": "2", "Gamma": "3"}
    groups = environment.area_groups(dim, by_name, ["1", "2", "3"])
    assert groups["1"] == ["1"]
    assert groups["084"] == ["1", "2"]
    assert groups["083"] == ["1"]  # Christiansø is not a municipality and is left out
    dim = pd.DataFrame({"area_code": ["084"], "municipalities": ["Alpha, Delta"]})
    assert "084" not in environment.area_groups(dim, by_name, ["1", "2", "3"])


# --- the source file: when each layer was built and which vintage it holds ---------------------

import datetime as dt
import json
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent.parent / "data" / "reference"


def layer(built="2026-12-11", vintage="2024", **more):
    return {"built": built, "vintage": vintage, "publisher": "Aarhus University (DCE)",
            "licence": "CC BY 4.0", "source": "luft:ID7_Luft_Koncentration_2024_PM2_5",
            "basis": "the layer's name", "script": "scripts/build_environment.py", **more}


def test_a_vintage_is_read_from_the_year_in_a_layer_name_or_an_address():
    assert environment.year_in("luft:ID7_Luft_Koncentration_2024_PM2_5") == "2024"
    assert environment.year_in("ftp://ftp.sdfe.dk/planlov/2026/{folder}/hav_farekort.gpkg") == "2026"
    with pytest.raises(ValueError, match="no year"):
        environment.year_in("dai:habitat_omr")
    with pytest.raises(ValueError, match="more than one"):
        environment.year_in("a_2023_b_2024")


def test_the_source_holds_every_layer_and_the_date_of_the_oldest():
    record = environment.update_source(None, {"pm25": layer("2026-12-11"), "no2": layer("2026-12-16")})
    assert record["built"] == "2026-12-11"
    assert list(record["layers"]) == ["no2", "pm25"]


def test_building_some_layers_again_keeps_the_others_and_moves_the_oldest_date():
    held = environment.update_source(None, {"pm25": layer("2026-12-11"), "no2": layer("2026-12-16")})
    again = environment.update_source(held, {"pm25": layer("2027-12-02")})
    assert again["layers"]["no2"]["built"] == "2026-12-16"
    assert again["built"] == "2026-12-16"  # no2 is now the oldest: a rebuild of pm25 alone does not renew the file


@pytest.mark.parametrize("change, match", [
    ({"built": "11 December 2026"}, "date"),
    ({"built": ""}, "no built"),
    ({"vintage": ""}, "vintage"),
    ({"publisher": ""}, "publisher"),
])
def test_a_layer_without_a_proper_date_vintage_or_publisher_is_refused(change, match):
    with pytest.raises(ValueError, match=match):
        environment.update_source(None, {"pm25": layer(**change)})


def test_the_published_source_describes_exactly_the_measures_and_periods_in_the_file():
    record = json.loads((REFERENCE / "environment_source.json").read_text(encoding="utf-8"))
    table = pd.read_csv(REFERENCE / "environment.csv", dtype=str)
    periods = table.groupby("indicator").period.agg(lambda s: sorted(set(s)))
    assert set(record["layers"]) == set(periods.index)
    for key, found in record["layers"].items():
        assert periods[key] == [found["vintage"]], key
        assert dt.date.fromisoformat(found["built"]) <= dt.date.today(), key
    assert record["built"] == min(found["built"] for found in record["layers"].values())
