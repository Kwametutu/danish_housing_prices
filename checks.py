"""What a delivery must pass before it may replace what is published."""

import datetime as dt
import io
import json
import re
from collections.abc import Callable
from pathlib import Path

import pandas as pd

import context
import housing
import market
import parishes
import places
import postcodes
import weather


class Refused(Exception):
    """The delivery is not published; what is already published stays."""


class Waiting(Exception):
    """A publisher has started a new quarter but one of its tables is not there yet."""


# What a person may accept, one key for each guard that can be waived: ``--accept-<key>`` on
# the command line. ``--accept-revisions`` accepts all of them. A key waives its own guard and
# no other, so that a yearly rescue of one kind does not switch off the rest.
ACCEPTS = {
    "trimmed-history": "published yearly figures that have left the history (a window moved on)",
    "older-release": "a publisher, or a reference table, showing an older release than published",
    "lost-categories": "a category that a question asking for all of them no longer gets",
    "rewritten-figures": "settled figures that are not prices having been rewritten",
    "rewritten-prices": "prices having moved, or settled prices having been rewritten",
    "reference-rebuild": "a rebuilt reference table (distances, climate outlook) that moved far or shrank",
}


def accepted(accept_revisions: bool, accept) -> Callable[[str], bool]:
    """A function saying whether a person has accepted ``key``; unknown keys are an error."""
    unknown = sorted(set(accept) - set(ACCEPTS))
    if unknown:
        raise ValueError(f"unknown key {unknown}: choose from "
                         + ", ".join(f"accept-{k}" for k in ACCEPTS))
    return lambda key: bool(accept_revisions) or key in accept


DST_COLUMNS = {
    "ej56.csv": ["OMRÅDE", "EJENDOMSKATE", "TAL", "TID", "INDHOLD"],
    "ejen77.csv": ["OMRÅDE", "EJENDOMSKATE", "BNØGLE", "OVERDRAG", "TID", "INDHOLD"],
}
PX_VARIABLES = {
    "bm010": ["prices of completed transactions", "property category", "area", "time"],
    "bm020": ["type of movement", "property category", "area", "time"],
    "bm030": ["property category", "area", "time"],
}
PX_FILES = [f"{table}_{category}.px" for table in PX_VARIABLES for category in market.PROPERTY_CODES]
EXPECTED = [*DST_COLUMNS, "nuts_v1_2007_dk.csv", *PX_FILES, *context.QUERIES,
            *postcodes.FILES, postcodes.RESIDENTS_FILE, *places.FILES, *parishes.FILES, *weather.FILES]

# How often each source normally releases something new.
RHYTHM = {
    "finans_danmark": "quarterly", "EJ56": "quarterly", "EJEN77": "quarterly",
    "FOLK1A": "quarterly", "STRAF11": "quarterly",
    "PRIS01": "monthly", "AUP01": "monthly", "DNRNURI": "monthly", "DNRENTM": "monthly",
    "INDKP106": "yearly", "AFSTB4": "yearly", "BEV107": "yearly", "BOERN8": "yearly",
    "BOL102": "yearly", "BOL101": "yearly", "HFUDD11": "yearly", "KVOTIEN": "yearly", "PSKAT": "yearly",
    "BYGV33": "quarterly",
    # The population projection gets a new table number each year (FRKM126 is 2026's):
    # when this one is reported late, point context.QUERIES at the next.
    "EJDFOE1": "yearly", "FRKM126": "yearly", "UHELDK1": "yearly", "AED16": "yearly", "IDRFAC01": "yearly",
    "TVANG3": "yearly", "ERHV2": "yearly",
    # No fixed rhythm: land cover is mapped now and then, the doctor figures are new.
    "AREALDK2": "irregular", "SUNDAF01": "irregular",
    "BIL710": "yearly", "LABY51": "yearly", "POSTNR2": "yearly", "SOGN1": "yearly", "BY1": "yearly", "KMGALDER": "yearly", "KMSTA005": "yearly", "KMST007A": "yearly", "KMSTA009": "yearly", "LABY07": "yearly", "LABY24": "yearly", "LABY25": "yearly", "HISBK": "yearly",
    "FOD207": "yearly", "FOD407": "yearly", "NEET4": "yearly",
    "RAS200": "yearly", "KY044": "yearly", "LABY14": "yearly", "LABY11": "yearly", "BU43": "yearly",
    "INDOPH1": "yearly", "LIGEDI2": "irregular",
    "KVSTEM1": "irregular",
    "DMI": "yearly", "ENERGINET": "monthly",
}
# The most days to wait before saying a source is late: its rhythm and a margin.
PATIENCE = {"monthly": 50, "quarterly": 130, "yearly": 460}
# Energinet is stamped with the last finished month, whose figures come out during the next one.
SOURCE_PATIENCE = {"ENERGINET": 80}


# Sources a person refreshes by hand: name -> (file in data/reference, field with the date, rhythm).
# The rhythm is a key of PATIENCE. ``scripts/health_check.py`` reads this table; a new manual source
# is added here, and a test holds every file and field to exist.
MANUAL = {
    "OpenStreetMap extract": ("distances_source.json", "extract_timestamp", "yearly"),
    "Overture Maps release": ("overture_source.json", "release", "yearly"),
    "DMI Climate Atlas": ("outlook_source.json", "retrieved", "yearly"),
    "OpenStreetMap railway network": ("transport_source.json", "built", "quarterly"),
    "OpenStreetMap forest and beaches": ("green_source.json", "built", "yearly"),
    # The date of the oldest map layer (``environment.update_source``). Rebuilt by hand, once a year.
    "Environment layers": ("environment_source.json", "built", "yearly"),
    # Greenhouse gas estimates by municipality, fetched by hand: a new year appears once a year.
    "Climate TRACE emissions": ("climate_trace_source.json", "retrieved", "yearly"),
}
QUIET_DAYS = 2  # the most days without a run that ended well, three runs a day
TEST_SECONDS_WARN = 900  # three fifths of the job's limit: time to act before a run is lost to it
TEST_TIME = re.compile(r"\] tests: exit \d+ after (\d+) s of the (\d+) s allowed")
# What the job writes when a run has ended well: after the tests and the push, never earlier (the
# pipeline's own "published:" line comes before the tests, which can still fail).
RUN_ENDED_WELL = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] (ok:|published and pushed)")


def manual_overdue(reference: Path, today: dt.date) -> list[tuple[str, int]]:
    """Manual sources older than their rhythm allows: (name, days since the date they carry)."""
    late = []
    for name, (file, field, rhythm) in MANUAL.items():
        stamp = json.loads((reference / file).read_text(encoding="utf-8"))[field]
        age = (today - dt.date.fromisoformat(stamp[:10])).days
        if age > PATIENCE[rhythm]:
            late.append((name, age))
    return sorted(late)


def last_success(log_text: str) -> dt.datetime | None:
    """When the last run that ended well finished, from the refresh's log."""
    found = [m.group(1) for line in log_text.splitlines() if (m := RUN_ENDED_WELL.match(line))]
    return dt.datetime.fromisoformat(found[-1]) if found else None


def suite_seconds(log_text: str) -> tuple[int, int] | None:
    """How long the job's latest run of the tests took, and the time it was allowed."""
    found = TEST_TIME.findall(log_text)
    return (int(found[-1][0]), int(found[-1][1])) if found else None


def released_on(releases: dict, source: str) -> str | None:
    """The day a source last released, as YYYY-MM-DD."""
    if source == "finans_danmark":
        stamp = releases.get("finans_danmark_released")
    else:
        stamp = releases.get("table_updated", {}).get(source)
    return stamp[:10] if stamp else None


def overdue(releases: dict, today: dt.date) -> list[tuple[str, int]]:
    """Sources that should have released again by now: (source, days since the last)."""
    late = []
    for source, rhythm in RHYTHM.items():
        day = released_on(releases, source)
        if day and rhythm in PATIENCE:
            age = (today - dt.date.fromisoformat(day)).days
            if age > SOURCE_PATIENCE.get(source, PATIENCE[rhythm]):
                late.append((source, age))
    # A table held at its last copy because the publisher did not offer it is late on its own, even while
    # the others release (the newest date of the three would hide it).
    for table, stamp in releases.get("finans_danmark_tables", {}).items():
        if stamp:
            age = (today - dt.date.fromisoformat(stamp[:10])).days
            if age > PATIENCE["quarterly"]:
                late.append((table, age))
    return sorted(late)
MISSING = ".."  # how both publishers write "no figure"
NUMBER = r"-?\d+(\.\d+)?"
# Wide bounds: they catch a shifted column or a changed unit, not an unusual market.
BOUNDS = {
    "price_index": (1, 1000),
    "avg_price_dkk_thousand": (10, 100_000),
    "sales_in_price": (0, 200_000),
    "price_per_m2": (500, 300_000),
    "sales": (0, 200_000),
    "days_on_market": (1, 3000),
}
KEY = ["area_code", "property_code", "year", "quarter"]
LOST_VALUES = 0.01  # share of published figures a new delivery may leave blank
HISTORY_REWRITTEN = 0.05  # share of final figures that may change without a person's yes
# Calibrated on 2005-2026: the newest quarter never had under 90% as many figures as the
# four before it, the national price never moved more than 12% in a quarter, and at most
# 6% of the areas moved more than 30%.
QUARTER_COVERAGE = 0.8
NATIONAL_MOVE = 0.30
AREAS_MOVING = 0.20  # share of areas that may move more than NATIONAL_MOVE in one quarter
BIG_REVISION = 0.25
BIG_REVISIONS = 0.10  # share of recent (preliminary) prices that may change that much
SERIES_REWRITTEN = 0.20  # share of one area's final figures that may change
PRICES = ("price_per_m2", "price_index", "avg_price_dkk_thousand")


def _unreadable(values: pd.Series) -> list[str]:
    odd = values[(values != MISSING) & ~values.str.fullmatch(NUMBER)]
    return odd.unique()[:5].tolist()


def responses(raw: dict[str, str]) -> list[str]:
    """Check the files as received; return warnings, raise ``Refused`` on a fault."""
    warnings = []
    absent = [name for name in EXPECTED if name not in raw]
    if absent:
        raise Refused(f"not delivered: {', '.join(absent)}")
    for name in EXPECTED:
        text = raw[name].lstrip("﻿").lstrip()
        if not text or text.startswith("<"):
            raise Refused(f"{name} is empty or a web page, not data")

    for name, columns in DST_COLUMNS.items():
        frame = pd.read_csv(io.StringIO(raw[name].lstrip("﻿")), sep=";", dtype=str)
        lost = [c for c in columns if c not in frame.columns]
        if lost:
            raise Refused(f"{name} has lost the column {', '.join(lost)}")
        new = [c for c in frame.columns if c not in columns]
        if new:
            warnings.append(f"{name} has a new column that is not used: {', '.join(new)}")
        odd = _unreadable(frame.INDHOLD.fillna(""))
        if odd:
            raise Refused(f"{name} holds values that are not numbers: {', '.join(odd)}")
        repeated = frame.duplicated([c for c in columns if c != "INDHOLD"])
        if repeated.any():
            raise Refused(f"{name} gives {int(repeated.sum())} figure(s) twice")

    nuts = raw["nuts_v1_2007_dk.csv"].lstrip("﻿").splitlines()[0].split(";")
    if not {"CODE", "LEVEL", "TITLE"} <= set(nuts):
        raise Refused("nuts_v1_2007_dk.csv has lost a column")

    for name in PX_FILES:
        try:
            cells = market.parse_px(raw[name])
        except (KeyError, ValueError, IndexError) as error:
            raise Refused(f"{name} cannot be read: {error}") from error
        wanted = PX_VARIABLES[name.split("_")[0]]
        if sorted(c for c in cells.columns if c != "value") != sorted(wanted):
            raise Refused(f"{name} no longer holds {', '.join(wanted)}")
        tokens = pd.Series([t.strip('"') for t in market.data_tokens(raw[name])], dtype=str)
        odd = _unreadable(tokens)
        if odd:
            raise Refused(f"{name} holds values that are not numbers: {', '.join(odd)}")
    try:
        context.check(raw)
    except context.Bad as reason:
        raise Refused(str(reason)) from reason
    return warnings


def _quarter(frame: pd.DataFrame) -> pd.Series:
    return frame.year * 4 + frame.quarter - 1


def _name(quarter: int) -> str:
    return f"{quarter // 4} Q{quarter % 4 + 1}"


def _newest_quarter(name: str, fact: pd.DataFrame) -> list[str]:
    """The newest quarter holds about as many figures as the ones before it.

    Returns the measures that are not there at all yet.
    """
    absent = []
    when = _quarter(fact)
    last = int(when.max())
    for measure in (c for c in BOUNDS if c in fact):
        counts = fact[measure].notna().groupby(when).sum()
        usual = counts.loc[last - 4 : last - 1].median()
        found = int(counts.get(last, 0))
        if not usual > 0:
            continue
        if found == 0:
            absent.append(f"{name} has no {measure} for {_name(last)} yet")
        elif found < QUARTER_COVERAGE * usual:
            raise Refused(
                f"{name}: only {found} {measure} figures for {_name(last)}, "
                f"usually about {usual:.0f}"
            )
    return absent


def _sudden_move(name: str, fact: pd.DataFrame, accept_revisions: bool) -> None:
    """Prices do not jump across the board in one quarter."""
    when = _quarter(fact)
    last = int(when.max())
    for measure in (c for c in PRICES if c in fact):
        wide = (
            fact.assign(t=when)[lambda f: f.t >= last - 1]
            .pivot(index=["area_code", "property_code"], columns="t", values=measure)
            .astype("float64")
        )
        if last not in wide or last - 1 not in wide:
            continue
        move = (wide[last] / wide[last - 1] - 1).abs().dropna()
        if not len(move):
            continue
        national = move[move.index.get_level_values("area_code") == "000"]
        if (
            (national > NATIONAL_MOVE).any() or (move > NATIONAL_MOVE).mean() > AREAS_MOVING
        ) and not accept_revisions:
            raise Refused(
                f"{name}: {measure} moved more than {NATIONAL_MOVE:.0%} in {_name(last)} for "
                "the country or many areas. If that is real, run again with --accept-rewritten-prices "
                "(or --accept-revisions for every guard)"
            )


def tables(
    facts: dict[str, pd.DataFrame], areas: dict[str, set[str]], accept_revisions: bool = False
) -> None:
    """Check the shaped tables: one row per key, every area there, figures plausible.

    Raises ``Waiting`` only when nothing else is wrong and part of a new quarter is
    still to come.
    """
    absent = []
    for name, fact in facts.items():
        if fact[KEY].isna().any().any():
            raise Refused(f"{name} has a row with no area, property type or quarter")
        if fact.duplicated(KEY).any():
            raise Refused(f"{name} holds a row twice")
        missing = areas[name] - set(fact.area_code)
        if missing or set(fact.property_code) != set(housing.PROPERTY_TYPES):
            raise Refused(f"{name} is missing areas or property types: {sorted(missing)}")
        for column, (low, high) in BOUNDS.items():
            if column not in fact:
                continue
            values = fact[column].astype("float64")
            bad = fact[(values < low) | (values > high)]
            if len(bad):
                row = bad.iloc[0]
                raise Refused(
                    f"{name}: {len(bad)} {column} outside {low} to {high}, first "
                    f"{row[column]} for area {row.area_code}, {row.year} Q{row.quarter}"
                )
        _sudden_move(name, fact, accept_revisions)
        absent += _newest_quarter(name, fact)
    if absent:
        raise Waiting("; ".join(absent))


def _rewrites(name: str, measure: str, before: pd.Series, after: pd.Series, final: pd.Series) -> None:
    """Catch what a table-wide share misses: one area rewritten, or recent prices off."""
    both = before.notna() & after.notna()
    move = ((after - before) / before).abs()
    recent = both & ~final
    if recent.sum() >= 20 and (move[recent] > BIG_REVISION).mean() > BIG_REVISIONS:
        share = (move[recent] > BIG_REVISION).mean()
        raise Refused(
            f"{name}: {share:.0%} of recent {measure} figures changed by more than "
            f"{BIG_REVISION:.0%}. If the publisher meant it, run again with --accept-rewritten-prices "
            "(or --accept-revisions for every guard)"
        )
    settled = both & final
    series = (move[settled] > 0.01).groupby(level=["area_code", "property_code"])
    rewritten = series.sum()
    rewritten = rewritten[(rewritten >= 8) & (series.mean() > SERIES_REWRITTEN)]
    if len(rewritten):
        area, kind = rewritten.index[0]
        raise Refused(
            f"{name}: the settled {measure} history of area {area}, type {kind} was rewritten "
            f"({int(rewritten.iloc[0])} quarters). If the publisher meant it, run again with "
            "--accept-rewritten-prices (or --accept-revisions for every guard)"
        )


def compare(name: str, held: pd.DataFrame, new: pd.DataFrame, accept_revisions: bool) -> pd.DataFrame:
    """Hold a new table against the published one and list every figure that changed.

    Raises ``Refused`` when rows or figures vanish, when the newest quarter is older,
    or when much of the settled history differs and no one has accepted that.
    """
    order = lambda f: (f.year * 4 + f.quarter).max()
    if len(new) < len(held):
        raise Refused(f"{name} has {len(new)} rows, fewer than the {len(held)} published")
    if order(new) < order(held):
        raise Refused(f"{name} ends on an older quarter than what is published")
    old, now = held.set_index(KEY), new.set_index(KEY)
    gone = old.index.difference(now.index)
    if len(gone):
        raise Refused(f"{name}: {len(gone)} published rows vanished")
    now = now.loc[old.index]
    final = ~old.preliminary.astype(bool)
    changes = []
    for measure in (c for c in old.columns if c in now.columns and c != "preliminary"):
        before = pd.to_numeric(old[measure]).astype("float64")
        after = pd.to_numeric(now[measure]).astype("float64")
        had = before.notna()
        blanked = int((had & after.isna()).sum())
        if blanked > LOST_VALUES * had.sum():
            raise Refused(f"{name}: {blanked} published {measure} figures are now missing")
        differs = had & ((before - after).abs() > 1e-9) | (had & after.isna())
        rewritten = int((differs & final).sum())
        if rewritten > HISTORY_REWRITTEN * max(int((had & final).sum()), 1) and not accept_revisions:
            raise Refused(
                f"{name}: {rewritten} settled {measure} figures changed. If the publisher "
                "meant it, run again with --accept-rewritten-prices (or --accept-revisions for every guard)"
            )
        if measure in PRICES and not accept_revisions:
            _rewrites(name, measure, before, after, final)
        changed = pd.DataFrame({"old": before[differs], "new": after[differs]}).reset_index()
        changed.insert(0, "table", name)
        changed.insert(5, "measure", measure)
        changes.append(changed)
    return pd.concat(changes, ignore_index=True)
