"""Refresh the data: ask, download, check, compare, publish all or nothing.

    uv run python pipeline.py              # only if a publisher has something new
    uv run python pipeline.py --force      # download again whatever the dates say
    uv run python pipeline.py --offline    # rebuild from the files already downloaded

Layers under ``data/``: ``bronze`` holds each file as received, ``silver`` one typed
table per publisher table, ``gold`` exactly what the dashboard reads. The release
dates in ``gold/sources.json`` move only when the new data are published, so a run
that fails is tried again next time.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import signal
import sys
import time
from pathlib import Path

import pandas as pd

import checks
import context
import distances
import emissions
import extract
import history
import housing
import market
import parishes
import places
import postcodes
import reference
import sdg
import sdg_progress
import waste
import weather

FACTS = ("fact_housing_prices.csv", "fact_square_metre_prices.csv")
AREA_FACTS, ECONOMY = "fact_area_indicators.csv", "fact_economy.csv"
TAX_RATES = "fact_tax_rates.csv"
SDG_DIM, SDG_FACT = "dim_sdg_indicator.csv", "fact_sdg_scores.csv"
SDG_PROGRESS = "fact_sdg_progress.csv"
HOME_STOCK = context.HOME_STOCK
WEATHER, OUTLOOK = "fact_weather_years.csv", "fact_climate_outlook.csv"
# From DMI's Climate Atlas, which is published about once a year (scripts/build_outlook.py).
OUTLOOK_SOURCE = housing.DATA / "reference" / "climate_outlook.csv"
# From OpenStreetMap, once a year or less (scripts/build_distances.py).
DISTANCES_SOURCE = housing.DATA / "reference" / "distances_postcode.csv"
KINDS_SOURCE = housing.DATA / "reference" / "municipality_groups.csv"  # scripts/fetch_municipality_groups.py
# Greenhouse gas estimates by municipality, one file per publisher (scripts/build_climate_trace.py).
EMISSIONS_FOLDER = housing.DATA / "reference"
TIME_LIMIT = 20 * 60
PRICES_MAY_WAIT = 10  # days between a quarter's first and last price table


class TimeUp(Exception):
    """The run took too long. Raised inside it, so that half-written files are put back."""


def _time_up(*_):
    raise TimeUp(f"stopped after {TIME_LIMIT // 60} minutes")


def _csv(frame: pd.DataFrame) -> str:
    return frame.to_csv(index=False, lineterminator="\n")


def _json(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def log(message: str) -> None:
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {message}", flush=True)


def build(raw: dict[str, str]) -> tuple[dict, dict, dict]:
    """Silver tables, gold tables and the area codes each fact must cover."""
    of = lambda table: [raw[n] for n in checks.PX_FILES if n.startswith(table)]
    silver = {
        **housing.silver(raw["ej56.csv"], raw["ejen77.csv"]),
        **market.silver(of("bm010"), of("bm020"), of("bm030")),
    }
    nuts = raw["nuts_v1_2007_dk.csv"]
    members = housing.municipalities(nuts)
    towns = market.with_kinds(market.dim_areas(raw["bm010_1.px"], nuts),
                              pd.read_csv(KINDS_SOURCE, dtype=str))
    gold = {
        "fact_housing_prices.csv": housing.shape(raw["ej56.csv"], raw["ejen77.csv"]),
        "fact_square_metre_prices.csv": market.shape(of("bm010"), of("bm020"), of("bm030")),
        "dim_area.csv": pd.DataFrame(
            {
                "area_code": code,
                "area_name": name,
                "area_group": group,
                "municipalities": ", ".join(members.get(code, [])),
            }
            for code, (name, group) in housing.AREAS.items()
        ),
        "dim_municipality.csv": towns,
        "dim_indicator.csv": context.dictionary(),
    }
    every_area = sorted(set(towns.area_code) | set(housing.AREAS))
    gold[AREA_FACTS] = context.area_indicators(raw, every_area)
    gold[SDG_DIM], gold[SDG_FACT] = sdg.build(
        gold[AREA_FACTS], set(towns.area_code[towns.level == "municipality"]))
    gold[waste.FACT], gold[waste.GATE] = waste.build(
        raw, sorted(towns.area_code[towns.level == "municipality"]))
    gold[ECONOMY] = context.economy(raw)
    gold[TAX_RATES] = context.tax_rates(raw, every_area)
    gold[HOME_STOCK] = context.home_stock(raw, every_area)
    gold[history.FACT] = history.build(raw, every_area)
    gold[SDG_PROGRESS] = sdg_progress.build(
        gold[history.FACT], gold[SDG_DIM], set(towns.area_code[towns.level == "municipality"]))
    held = lambda table: [raw[n] for n in postcodes.FILES if n.startswith(table)]
    gold[postcodes.FACT] = postcodes.shape(held("bm011"), held("bm021"))
    gold[postcodes.DIM] = postcodes.areas(
        raw["bm011_1.px"], raw[postcodes.RESIDENTS_FILE],
        set(towns.area_code[towns.level == "municipality"]))
    gold[places.DIM] = places.shape(
        raw["postnr2_values.json"], raw[postcodes.RESIDENTS_FILE], raw["sogn1_values.json"],
        raw["by1_values.json"], set(towns.area_code[towns.level == "municipality"]))
    gold[parishes.DIM], gold[parishes.FACT] = parishes.shape(
        raw, raw["sogn1_values.json"], raw["postnr2_values.json"],
        set(towns.area_code[towns.level == "municipality"]))
    years = weather.yearly(raw)
    gold[WEATHER] = years[years.area_code.isin(every_area)].reset_index(drop=True)
    gold[distances.FACT] = pd.read_csv(DISTANCES_SOURCE, dtype={"postcode": str, "area_code": str})
    outlook = pd.read_csv(OUTLOOK_SOURCE, dtype={"area_code": str})
    gold[OUTLOOK] = outlook[outlook.area_code.isin(every_area)].reset_index(drop=True)
    towns_only = set(towns.area_code[towns.level == "municipality"])
    gold[emissions.FACT] = pd.concat([emissions.shape(
        source, pd.read_csv(EMISSIONS_FOLDER / f"{source.name}.csv", dtype={"area_code": str}),
        gold[history.FACT], towns_only) for source in emissions.SOURCES], ignore_index=True)
    areas = {
        "fact_housing_prices.csv": set(housing.AREAS),
        "fact_square_metre_prices.csv": {
            "000" if c == "00" else c for c in extract.market_areas(nuts)
        },
    }
    return silver, gold, areas


def _bronze(root: Path, name: str) -> str:
    """A held download, byte for byte."""
    return (root / "bronze" / name).read_bytes().decode("utf-8")


def _checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def outdated(root: Path, releases: dict, force: bool = False) -> list[str]:
    """The files that must be fetched: new release, new question, missing or damaged."""
    requests = extract.requests()
    path = root / "bronze" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if force or "requests" not in manifest:
        return sorted(requests)
    before = manifest["releases"]
    wanted = []
    for name, (source, question) in requests.items():
        held = root / "bronze" / name
        if (
            not held.exists()
            or _checksum(held.read_bytes()) != manifest["sha256"].get(name)
            or manifest["requests"].get(name) != _checksum(question.encode("utf-8"))
            or (source and _moved(before, releases, source, name))
        ):
            wanted.append(name)
    # The classification has no release date, so it comes along with any download.
    if wanted and extract.NUTS_FILE not in wanted:
        wanted.append(extract.NUTS_FILE)
    return sorted(wanted)


def _moved(before: dict, now: dict, source: str, name: str) -> bool:
    """Has the release behind the file ``name`` moved?

    A Finans Danmark file follows its own table, so a table the publisher did not offer (and so
    kept its published date) is not asked for again while the others are.
    """
    table = extract._px_files().get(name, (None,))[0]
    if source == extract.FINANS_DANMARK and table:
        old, new = before.get("finans_danmark_tables"), now.get("finans_danmark_tables")
        if old and new and table in old and table in new:
            return old[table] != new[table]
    return _stamp(before, source) != _stamp(now, source)


def _stamp(releases: dict, source: str) -> str | None:
    if source == extract.FINANS_DANMARK:
        # One date per table, so that a correction to any of the three is noticed.
        tables = releases.get("finans_danmark_tables")
        return json.dumps(tables, sort_keys=True) if tables else releases.get("finans_danmark_released")
    return releases.get("table_updated", {}).get(source)


def _older_month(power: str, kept: str) -> str | None:
    """The month ``power`` is for, when all of it is one month before ``kept``; else None.

    Anything else (an error page, two months, the same month) goes on to the checks.
    """
    months = {line.split(";")[0] for line in power.strip().split("\n")[1:]}
    if len(months) != 1 or not extract.month_ended(kept):   # a held month still in progress was provisional
        return None
    month = months.pop()
    return month if re.fullmatch(r"\d{4}-\d{2}-\d{2}", month) and month < kept else None


def gone_back(published: dict, releases: dict) -> list[str]:
    """Sources whose latest release is older than the one already published."""
    old = {**published.get("table_updated", {}), **published.get("finans_danmark_tables", {}),
           "finans_danmark": published.get("finans_danmark_released", "")}
    new = {**releases.get("table_updated", {}), **releases.get("finans_danmark_tables", {}),
           "finans_danmark": releases.get("finans_danmark_released", "")}
    # A date that is missing on either side says nothing about which release is older.
    # An Energinet month published before it had ended was provisional, so a finished earlier month replaces it.
    return sorted(name for name, stamp in old.items() if stamp and new.get(name) and new[name] < stamp
                  and not (name == "ENERGINET" and not extract.month_ended(stamp)))


def _held(root: Path, name: str) -> pd.DataFrame | None:
    path = root / "gold" / name
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"area_code": str, "property_code": str, "postcode": str})


def _write_all(files: dict[Path, str]) -> None:
    """Write every file or none: on any failure the earlier contents come back."""
    before = {path: path.read_bytes() if path.exists() else None for path in files}
    temporary = []
    try:
        for path, text in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            temporary.append(part)
            part.write_bytes(text.encode("utf-8"))
        for path in files:
            os.replace(path.with_name(path.name + ".part"), path)
    except BaseException:
        for path, content in before.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
        raise
    finally:
        for part in temporary:
            part.unlink(missing_ok=True)


def run(root: Path, source, force=False, offline=False, accept_revisions=False,
        accept: tuple[str, ...] = ()) -> str:
    """One refresh of the data folder ``root``; returns what happened.

    Raises ``checks.Refused`` when the delivery must not be published. A person can accept
    what a guard refused: ``accept`` names the guards (the keys of ``checks.ACCEPTS``) and
    ``accept_revisions`` stands for all of them.
    """
    ok = checks.accepted(accept_revisions, accept)
    sources_file = root / "gold" / "sources.json"
    published = json.loads(sources_file.read_text(encoding="utf-8")) if sources_file.exists() else None
    fetched: dict[str, str] = {}
    if offline:
        raw = {n: _bronze(root, n) for n in checks.EXPECTED}
        releases = published
    else:
        releases = source.releases()
        # A publisher that did not answer keeps the date we have.
        for name, stamp in releases.get("table_updated", {}).items():
            if stamp is None and published:
                releases["table_updated"][name] = published.get("table_updated", {}).get(name)
        # So does a Finans Danmark table that offered no file: its files stay as they are.
        for name, stamp in releases.get("finans_danmark_tables", {}).items():
            if stamp is None and published:
                releases["finans_danmark_tables"][name] = published.get("finans_danmark_tables", {}).get(name)
        # Energinet has taken back its newest month before (18 December 2026). The month held is kept,
        # as when it does not answer, so that it cannot hold back the other publishers. No accept key
        # takes the older month: a measure may never move back in time (context.compare).
        power_held = (published or {}).get("table_updated", {}).get("ENERGINET")
        power_now = releases.get("table_updated", {}).get("ENERGINET")
        # Unless the month held had not ended: then it was provisional and the finished month replaces it.
        if power_held and power_now and power_now < power_held and extract.month_ended(power_held):
            releases["table_updated"]["ENERGINET"] = power_held
            log(f"warning: Energinet shows an older month ({power_now}) than the one held ({power_held}), "
                f"which is kept")
        if published and not ok("older-release") and (back := gone_back(published, releases)):
            raise checks.Refused(f"{', '.join(back)} shows an older release than the one published")
        for name, days in checks.overdue(releases, dt.date.today()):
            log(f"stale: {name} has released nothing for {days} days ({checks.RHYTHM.get(name, 'quarterly')})")
        wanted = outdated(root, releases, force)
        if releases == published and not wanted:
            return "no change: no publisher has released anything new"
        log(f"fetching {len(wanted)} of {len(extract.requests())} files")
        fetched = source.download(wanted) if wanted else {}
        # The power file says which month it is for, even when asking for the date failed.
        if weather.POWER_FILE in fetched and not releases["table_updated"].get("ENERGINET"):
            releases["table_updated"]["ENERGINET"] = extract.power_month(fetched[weather.POWER_FILE])
        # A full download can bring the older month too.
        if weather.POWER_FILE in fetched and (root / "bronze" / weather.POWER_FILE).exists():
            kept = extract.power_month(_bronze(root, weather.POWER_FILE))
            if older := _older_month(fetched[weather.POWER_FILE], kept):
                del fetched[weather.POWER_FILE]
                log(f"warning: Energinet shows an older month ({older}) than the one held ({kept}), "
                    f"which is kept")
        raw = {n: _bronze(root, n) for n in extract.requests() if n not in fetched} | fetched

    for warning in checks.responses(raw):
        log(f"warning: {warning}")
    for warning in context.unknown_columns(raw):
        log(f"warning: {warning}")
    held_raw = {n: _bronze(root, n) for n in context.QUERIES if (root / "bronze" / n).exists()}
    if not ok("lost-categories") and (lost := context.lost_categories(held_raw, raw)):
        raise checks.Refused("; ".join(lost))
    try:
        history.check_newest(raw)
        silver, gold, areas = build(raw)
    except context.Bad as reason:
        raise checks.Refused(str(reason)) from reason
    municipalities = gold["dim_municipality.csv"]
    municipalities = set(municipalities.area_code[municipalities.level == "municipality"])
    try:
        context.check_tables(gold[AREA_FACTS], gold[ECONOMY], municipalities)
        context.check_taxes(gold[TAX_RATES], municipalities)
        context.check_home_stock(gold[HOME_STOCK], municipalities)
        history.check(gold[history.FACT], gold[AREA_FACTS], municipalities)
        sdg.check(gold[SDG_DIM], gold[SDG_FACT], municipalities)
        sdg_progress.check(gold[SDG_PROGRESS], municipalities)
        postcodes.check(gold[postcodes.FACT])
        places.check(gold[places.DIM], municipalities)
        parishes.check(gold[parishes.DIM], gold[parishes.FACT], municipalities)
        distances.check(gold[distances.FACT], gold[postcodes.DIM])
        emissions.check(gold[emissions.FACT], municipalities)
        for spec in (reference.DISTANCES, reference.OUTLOOK):
            if (root / "gold" / spec.name).exists():
                log(reference.hold(spec, _held(root, spec.name), gold[spec.name],
                                   ok("reference-rebuild"), ok("older-release")))
        restated = []
        if (root / "gold" / postcodes.FACT).exists():
            restated.append(postcodes.compare(
                _held(root, postcodes.FACT), gold[postcodes.FACT], _held(root, postcodes.DIM),
                gold[postcodes.DIM], ok("rewritten-prices")))
        if (root / "gold" / TAX_RATES).exists():
            restated.append(context.compare_taxes(
                _held(root, TAX_RATES), gold[TAX_RATES], ok("rewritten-figures")))
        if (root / "gold" / HOME_STOCK).exists():
            restated.append(context.compare_home_stock(
                _held(root, HOME_STOCK), gold[HOME_STOCK], ok("rewritten-figures")))
        if (root / "gold" / history.FACT).exists():
            restated.append(history.compare(
                _held(root, history.FACT), gold[history.FACT], ok("rewritten-figures"),
                ok("trimmed-history")))
        if (root / "gold" / AREA_FACTS).exists():
            restated.append(context.compare(
                _held(root, AREA_FACTS), gold[AREA_FACTS], _held(root, ECONOMY), gold[ECONOMY],
                municipalities, ok("rewritten-figures")))
    except context.Bad as reason:
        raise checks.Refused(str(reason)) from reason

    waiting = None
    try:
        checks.tables({name: gold[name] for name in FACTS}, areas, ok("rewritten-prices"))
    except checks.Waiting as reason:
        waiting = reason
    # The postcode tables must have reached the same quarter as the municipal ones.
    municipal = gold["fact_square_metre_prices.csv"]
    if not waiting and postcodes.newest(gold[postcodes.FACT]) < postcodes.newest(municipal):
        waiting = "the postcode prices for the newest quarter are not there yet"

    texts = {name: _csv(frame) for name, frame in gold.items()}
    revisions = []
    for name in FACTS:
        held = _held(root, name)
        if held is not None:
            new = pd.read_csv(
                pd.io.common.StringIO(texts[name]), dtype={"area_code": str, "property_code": str}
            )
            revisions.append(checks.compare(name, held, new, ok("rewritten-prices")))
    log("rows: " + ", ".join(f"{name.removesuffix('.csv')} {len(frame):,}" for name, frame in gold.items()))
    if waiting:
        released = releases.get("finans_danmark_released")
        if not offline and released:
            days = (dt.date.today() - dt.date.fromisoformat(released[:10])).days
            if days > PRICES_MAY_WAIT:
                log(f"stale: the new prices have been incomplete for {days} days")
        kept = ""
        if not offline:
            # What was downloaded is as received and valid, so it is kept and the next run does not
            # fetch it again. The release dates in gold/sources.json move only on publication.
            _write_all({root / "bronze" / name: text for name, text in raw.items()}
                       | {root / "bronze" / "manifest.json": _manifest(root, raw, releases)})
            kept = f"; {len(fetched)} downloaded files kept"
        return f"waiting: {waiting}; nothing published yet{kept}"
    revisions += restated
    revisions = [r for r in revisions if len(r)]
    revised = pd.concat(revisions, ignore_index=True) if revisions else pd.DataFrame()
    changed = any(
        not (root / "gold" / name).exists()
        or (root / "gold" / name).read_bytes() != text.encode("utf-8")
        for name, text in texts.items()
    )
    # The list of revisions describes the last delivery that changed something.
    if changed:
        columns = ["table", *checks.KEY[:2], "year", "quarter", "measure", "old", "new"]
        texts["revisions.csv"] = _csv(revised.reindex(columns=columns))
    texts["sources.json"] = _json(releases)

    files = {root / "gold" / name: text for name, text in texts.items()}
    files |= {root / "silver" / f"{name}.csv": _csv(frame) for name, frame in silver.items()}
    if not offline:
        files |= {root / "bronze" / name: text for name, text in raw.items()}
        files[root / "bronze" / "manifest.json"] = _manifest(root, raw, releases)
    _write_all(files)

    rows = " and ".join(f"{len(gold[name]):,}" for name in FACTS)
    removed = int(revised.new.isna().sum()) if len(revised) else 0
    return f"published: {rows} rows; {len(revised)} earlier figures revised or removed ({removed} removed)"


def _manifest(root: Path, raw: dict[str, str], releases: dict) -> str:
    """What each downloaded file is and answers, and when this set was first fetched."""
    files = {n: _checksum(t.encode("utf-8")) for n, t in sorted(raw.items())}
    path = root / "bronze" / "manifest.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    same = old.get("sha256") == files
    fetched = old["fetched_at"] if same else f"{dt.datetime.now(dt.UTC):%Y-%m-%dT%H:%MZ}"
    requests = {n: _checksum(q.encode("utf-8")) for n, (_, q) in sorted(extract.requests().items())}
    return _json({"fetched_at": fetched, "releases": releases, "sha256": files, "requests": requests})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--force", action="store_true", help="download even if nothing is new")
    parser.add_argument("--offline", action="store_true", help="rebuild from data/bronze")
    parser.add_argument("--accept-revisions", action="store_true",
                        help="accept every guard below at once (use a narrower key when one will do)")
    for key, what in checks.ACCEPTS.items():
        parser.add_argument(f"--accept-{key}", action="append_const", const=key, dest="accept",
                            default=[], help=f"accept {what}")
    parser.add_argument("--data", type=Path, default=housing.DATA, help="data folder")
    options = parser.parse_args(argv)
    handler_before = signal.signal(signal.SIGALRM, _time_up)
    signal.alarm(TIME_LIMIT)
    began = time.monotonic()
    log(f"started (limit {TIME_LIMIT // 60} minutes)")
    code, outcome = 0, ""
    try:
        outcome = run(options.data, extract.Publishers(), options.force, options.offline,
                      options.accept_revisions, tuple(options.accept))
    except checks.Refused as reason:
        code, outcome = 1, f"failed: refused, {reason}"
    except Exception as error:
        code, outcome = 1, f"failed: {type(error).__name__}: {error}"
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, handler_before)
    # The outcome is the last line of the run: the job and the health check read the cause from it.
    log(f"finished after {time.monotonic() - began:.0f} s")
    log(outcome)
    return code


if __name__ == "__main__":
    sys.exit(main())
