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
