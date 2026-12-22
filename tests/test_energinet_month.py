"""Energinet shows the month in progress and may withdraw it, so only a month that has ended is taken.

On 18 December 2026 the refresh stored a December with 8.254 MW of onshore wind in Copenhagen; by 22 December
Energinet had withdrawn December and November (10.654 MW) was again its latest month.
"""
import datetime as dt
import json

import extract
import pipeline


def _records(*months):
    return json.dumps({"records": [
        {"Month": f"{m}T00:00:00", "MunicipalityNo": str(no), "SolarPowerCapacity": 1.0, "OnshoreWindCapacity": w}
        for m, w in months for no in (101, 147)]})


def _month(offset):
    first = dt.date.today().replace(day=1)
    for _ in range(-offset):
        first = (first - dt.timedelta(days=1)).replace(day=1)
    return first.isoformat()


def test_a_month_in_progress_is_not_taken(monkeypatch):
    now, last = _month(0), _month(-1)
    monkeypatch.setattr(extract, "_get", lambda url: _records((now, 8.254), (last, 10.654)))
    text = extract._power()
    assert extract.power_month(text) == last
    assert "8.254" not in text and "10.654" in text


def test_month_ended():
    assert extract.month_ended("2026-11-01", dt.date(2026, 12, 22))
    assert not extract.month_ended("2026-12-01", dt.date(2026, 12, 22))


def test_a_finished_month_replaces_a_held_month_that_was_in_progress():
    now, last = _month(0), _month(-1)
    power = f"Month;MunicipalityNo\n{last};101\n"
    assert pipeline._older_month(power, now) is None            # the held month was provisional: replaced
    older = f"Month;MunicipalityNo\n{_month(-2)};101\n"
    assert pipeline._older_month(older, last) == _month(-2)       # a finished held month still wins


def test_going_back_from_a_provisional_energinet_month_is_not_refused():
    now, last = _month(0), _month(-1)
    published = {"table_updated": {"ENERGINET": now, "EJ56": "2026-12-18"}}
    assert pipeline.gone_back(published, {"table_updated": {"ENERGINET": last, "EJ56": "2026-12-18"}}) == []
    assert pipeline.gone_back(published, {"table_updated": {"ENERGINET": last, "EJ56": "2026-11-01"}}) == ["EJ56"]
    finished = {"table_updated": {"ENERGINET": last}}
    assert pipeline.gone_back(finished, {"table_updated": {"ENERGINET": _month(-2)}}) == ["ENERGINET"]


def test_the_pipeline_keeps_a_finished_held_month_but_not_a_provisional_one():
    """The guard before the download: a finished held month still wins over an older one (no step back in time)."""
    source = (__import__("pathlib").Path(__file__).resolve().parents[1] / "pipeline.py").read_text()
    assert "power_now < power_held and extract.month_ended(power_held)" in source


def test_energinet_is_late_only_after_eighty_days():
    import checks
    releases = {"table_updated": {"ENERGINET": "2026-11-01"}}
    assert ("ENERGINET", 51) not in checks.overdue(releases, dt.date(2026, 12, 22))
    assert any(name == "ENERGINET" for name, _ in checks.overdue(releases, dt.date(2027, 1, 25)))
