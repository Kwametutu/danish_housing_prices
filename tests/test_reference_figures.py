"""Planted faults for the figure holds on the hand-built tables (audit items 3, 7 and 8).

The published files are the repository's own; each test changes a copy the way a faulty build
would and asserts what the hold says. A hold that never refused anything is unproven.
"""

import datetime as dt
import subprocess
from pathlib import Path

import pandas as pd
import pytest

import reference
import reference_jobs as jobs

ROOT = Path(__file__).resolve().parent.parent
TODAY = dt.date(2026, 12, 17)
ENVIRONMENT = pd.read_csv(ROOT / "data/reference/environment.csv", dtype=str)
GREEN = pd.read_csv(ROOT / "data/reference/green_shares.csv", dtype={"area_code": str})


def refused(spec, old, new):
    return reference.figures(spec, old, new, TODAY)


def scaled(frame, column, factor, where=None):
    out = frame.copy()
    rows = out.index if where is None else out.index[where(out)]
    out[column] = (out[column].astype(float) * factor).where(out.index.isin(rows), out[column].astype(float))
    return out


def test_the_published_tables_pass_their_own_holds():
    for spec, table in ((reference.ENVIRONMENT, ENVIRONMENT), (reference.GREEN, GREEN)):
        assert refused(spec, table, table.copy()) == ([], [])


@pytest.mark.parametrize("indicator,factor,tier", [
    ("natura", 1.25, "needs"),          # audit 7: x1.25 was published unseen
    ("natura", 0.5, "broken"),
    ("bathing", 2.0, "broken"),
    ("sea_flood", 3.0, "broken"),
    ("pm25", 1.5, "broken"),
])
def test_a_measure_on_another_scale_is_held(indicator, factor, tier):
    new = scaled(ENVIRONMENT, "value", factor, lambda t: t.indicator == indicator)
    broken, needs = refused(reference.ENVIRONMENT, ENVIRONMENT, new)
    assert (broken if tier == "broken" else needs), (broken, needs)
    if tier == "needs":
        assert not broken


def test_a_share_above_one_hundred_is_broken():
    new = ENVIRONMENT.copy()
    new.loc[(new.indicator == "natura").idxmax(), "value"] = "140"
    broken, _ = refused(reference.ENVIRONMENT, ENVIRONMENT, new)
    assert any("100" in reason for reason in broken)


def test_a_period_in_the_future_is_broken():
    new = ENVIRONMENT.copy()
    new.loc[new.indicator == "natura", "period"] = "2031"
    broken, _ = refused(reference.ENVIRONMENT, ENVIRONMENT, new)
    assert any("2031" in reason for reason in broken)


def test_a_period_gone_back_needs_a_person():
    new = ENVIRONMENT.copy()
    new.loc[new.indicator == "natura", "period"] = "2020"
    broken, needs = refused(reference.ENVIRONMENT, ENVIRONMENT, new)
    assert not broken and any("2020" in reason for reason in needs)


def test_a_vanished_indicator_and_vanished_rows():
    gone = ENVIRONMENT[ENVIRONMENT.indicator != "pm25"]
    broken, _ = refused(reference.ENVIRONMENT, ENVIRONMENT, gone)
    assert any("pm25" in reason for reason in broken)
    one_place = ENVIRONMENT[~((ENVIRONMENT.indicator == "natura") & (ENVIRONMENT.area_code == "101"))]
    broken, needs = refused(reference.ENVIRONMENT, ENVIRONMENT, one_place)
    assert not broken and needs


def test_blank_and_non_numeric_values_are_broken():
    blank = ENVIRONMENT.copy()
    blank.loc[blank.indicator == "natura", "value"] = ""
    assert refused(reference.ENVIRONMENT, ENVIRONMENT, blank)[0]
    text = ENVIRONMENT.copy()
    text.loc[0, "value"] = "12,5kr"
    assert refused(reference.ENVIRONMENT, ENVIRONMENT, text)[0]


def test_a_row_twice_is_broken():
    twice = pd.concat([ENVIRONMENT, ENVIRONMENT.iloc[:1]])
    assert refused(reference.ENVIRONMENT, ENVIRONMENT, twice)[0]


def test_an_empty_overpass_tile_is_not_a_real_looking_zero():
    """Audit 5: a municipality with no clipped shape became 0% forest. Zeros for most of a column are broken."""
    empty = GREEN.copy()
    empty["forest"] = 0.0
    broken, _ = refused(reference.GREEN, GREEN, empty)
    assert any("forest" in reason for reason in broken)
    some = GREEN.copy()
    some.loc[some.index[:30], "forest"] = 0.0  # a cut tile loses its towns: below four in five stay
    assert refused(reference.GREEN, GREEN, some)[0]
    few = GREEN.copy()
    few.loc[few.index[few.forest > 0][0], "forest"] = 0.0  # one town less is for a person to accept
    broken, needs = refused(reference.GREEN, GREEN, few)
    assert not broken and needs


def test_green_on_another_scale_or_missing_a_place():
    broken, _ = refused(reference.GREEN, GREEN, scaled(GREEN, "forest", 10))
    assert broken
    broken, _ = refused(reference.GREEN, GREEN, scaled(GREEN, "beach_km", 0.3))
    assert broken
    lost = GREEN[GREEN.area_code != "101"]
    broken, needs = refused(reference.GREEN, GREEN, lost)
    assert not broken and needs


# --- the same holds through a unit and through a push -------------------------------------------

def test_the_green_unit_refuses_a_zeroed_table(tmp_path):
    unit = next(u for u in jobs.UNITS if u.key == "green")
    before = {"data/reference/green_shares.csv": GREEN.to_csv(index=False).encode()}
    zeroed = GREEN.assign(forest=0.0)
    after = {"data/reference/green_shares.csv": zeroed.to_csv(index=False).encode()}
    with pytest.raises(jobs.Broken, match="forest"):
        jobs.hold(unit, before, after, accepted=True)  # no key accepts it


def test_the_green_unit_asks_a_person_for_a_small_loss():
    unit = next(u for u in jobs.UNITS if u.key == "green")
    few = GREEN.copy()
    few.loc[few.index[few.forest > 0][0], "forest"] = 0.0
    before = {"data/reference/green_shares.csv": GREEN.to_csv(index=False).encode()}
    after = {"data/reference/green_shares.csv": few.to_csv(index=False).encode()}
    with pytest.raises(jobs.NeedsYou):
        jobs.hold(unit, before, after)
    assert jobs.hold(unit, before, after, accepted=True)


def git(root, *args):
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(root)}
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env)


@pytest.fixture
def repo(tmp_path):
    """A small repository whose first commit is the published reference and map files."""
    for folder in ("data/reference", "data/geo/nature"):
        (tmp_path / folder).mkdir(parents=True)
    ENVIRONMENT.to_csv(tmp_path / "data/reference/environment.csv", index=False)
    GREEN.to_csv(tmp_path / "data/reference/green_shares.csv", index=False)
    for code in ("101", "147", "151", "153"):
        (tmp_path / f"data/geo/nature/{code}.json").write_text(
            '{"type":"FeatureCollection","features":[' + ",".join('{"n":%d}' % i for i in range(20)) + "]}")
    (tmp_path / "data/geo/municipalities.geojson").write_text(
        '{"type":"FeatureCollection","features":[' + ",".join('{"id":"%d"}' % i for i in range(98)) + "]}")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "published")
    return tmp_path


def test_a_push_of_nothing_changed_passes(repo):
    assert jobs.hold_committed(repo, "HEAD", TODAY) == []


def test_a_push_with_a_scaled_environment_table_is_refused(repo):
    scaled(ENVIRONMENT, "value", 3.0, lambda t: t.indicator == "sea_flood").to_csv(
        repo / "data/reference/environment.csv", index=False)
    with pytest.raises(jobs.Broken, match="sea_flood"):
        jobs.hold_committed(repo, "HEAD", TODAY)


def test_a_push_that_loses_a_nature_map_or_halves_one_is_refused(repo):
    (repo / "data/geo/nature/101.json").unlink()
    with pytest.raises(jobs.Broken, match="101.json"):
        jobs.hold_committed(repo, "HEAD", TODAY)
    git(repo, "checkout", "--", ".")
    (repo / "data/geo/nature/147.json").write_text('{"type":"FeatureCollection","features":[{"n":1}]}')
    with pytest.raises(jobs.Broken, match="147.json"):
        jobs.hold_committed(repo, "HEAD", TODAY)


def test_a_person_can_accept_what_only_needs_a_person(repo):
    scaled(ENVIRONMENT, "value", 1.25, lambda t: t.indicator == "natura").to_csv(
        repo / "data/reference/environment.csv", index=False)
    with pytest.raises(jobs.NeedsYou):
        jobs.hold_committed(repo, "HEAD", TODAY)
    assert jobs.hold_committed(repo, "HEAD", TODAY, accepted=True)
    scaled(ENVIRONMENT, "value", 3.0, lambda t: t.indicator == "natura").to_csv(
        repo / "data/reference/environment.csv", index=False)
    with pytest.raises(jobs.Broken):  # no acceptance covers a table on another scale
        jobs.hold_committed(repo, "HEAD", TODAY, accepted=True)


def test_a_missing_base_is_not_a_fault(repo):
    assert jobs.hold_committed(repo, "no-such-ref", TODAY) == []


def test_the_pre_push_hook_runs_the_hold_first():
    hook = (ROOT / ".githooks/pre-push").read_text()
    assert "--hold-committed" in hook and hook.index("--hold-committed") < hook.index("pytest")


def test_the_command_line_refuses_a_push_and_names_the_cause(repo, capsys, monkeypatch):
    monkeypatch.delenv("HOUSING_ACCEPT_REFERENCE", raising=False)
    assert jobs.main(["--root", str(repo), "--hold-committed", "HEAD"]) == 0
    scaled(ENVIRONMENT, "value", 3.0, lambda t: t.indicator == "bathing").to_csv(
        repo / "data/reference/environment.csv", index=False)
    assert jobs.main(["--root", str(repo), "--hold-committed", "HEAD"]) == jobs.FAILED
    assert "bathing" in capsys.readouterr().err
    scaled(ENVIRONMENT, "value", 1.25, lambda t: t.indicator == "natura").to_csv(
        repo / "data/reference/environment.csv", index=False)
    assert jobs.main(["--root", str(repo), "--hold-committed", "HEAD"]) == jobs.FAILED
    monkeypatch.setenv("HOUSING_ACCEPT_REFERENCE", "1")
    assert jobs.main(["--root", str(repo), "--hold-committed", "HEAD"]) == 0
