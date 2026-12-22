"""A station served by several kinds of train is one station, and one place to change (22 Dec 2026)."""
import json

import pandas as pd

import transport


def _rows():
    return pd.DataFrame([
        {"name": "Central", "mode": "rail", "lat": 55.67, "lon": 12.56, "area": "101", "change": True},
        {"name": "Central", "mode": "stog", "lat": 55.67, "lon": 12.56, "area": "101", "change": True},
        {"name": "Central", "mode": "metro", "lat": 55.67, "lon": 12.56, "area": "101", "change": True},
        {"name": "Harbour", "mode": "metro", "lat": 55.70, "lon": 12.59, "area": "101", "change": False},
        {"name": "Central", "mode": "rail", "lat": 56.15, "lon": 10.20, "area": "751", "change": False},
    ])


def test_a_station_with_three_kinds_of_train_counts_once():
    table = transport.counts(_rows(), ["101", "751", "461"])
    assert table.loc["101", "stations"] == 2 and table.loc["101", "change"] == 1
    assert (table.loc["101", "rail"], table.loc["101", "stog"], table.loc["101", "metro"]) == (1, 1, 2)
    assert table.loc["751", "stations"] == 1   # the same name in another municipality is another station
    assert table.loc["461", "stations"] == 0 and table.loc["461", "change"] == 0


def test_copenhagen_in_the_shipped_map_has_fewer_stations_than_rows():
    held = pd.DataFrame(json.loads(transport.FILE.read_text(encoding="utf-8"))["stations"])
    mine = held[held.area == "101"]
    table = transport.counts(held, ["101"])
    assert table.loc["101", "stations"] == mine.name.nunique() < len(mine)
    assert table.loc["101", "change"] == mine[mine.change].name.nunique() < int(mine.change.sum())
