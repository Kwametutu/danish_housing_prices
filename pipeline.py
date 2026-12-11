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
import signal
import sys
from pathlib import Path

import pandas as pd

import checks
import context
import extract
import housing
import market

FACTS = ("fact_housing_prices.csv", "fact_square_metre_prices.csv")
AREA_FACTS, ECONOMY = "fact_area_indicators.csv", "fact_economy.csv"
TAX_RATES = "fact_tax_rates.csv"
TIME_LIMIT = 20 * 60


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
    towns = market.dim_areas(raw["bm010_1.px"], nuts)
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
    gold[ECONOMY] = context.economy(raw)
    gold[TAX_RATES] = context.tax_rates(raw, every_area)
    areas = {
        "fact_housing_prices.csv": set(housing.AREAS),
        "fact_square_metre_prices.csv": {
            "000" if c == "00" else c for c in extract.market_areas(nuts)
        },
    }
    return silver, gold, areas


def _held(root: Path, name: str) -> pd.DataFrame | None:
    path = root / "gold" / name
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"area_code": str, "property_code": str})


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


def run(root: Path, source, force=False, offline=False, accept_revisions=False) -> str:
    """One refresh of the data folder ``root``; returns what happened.

    Raises ``checks.Refused`` when the delivery must not be published.
    """
    sources_file = root / "gold" / "sources.json"
    published = json.loads(sources_file.read_text(encoding="utf-8")) if sources_file.exists() else None
    if offline:
        raw = {n: (root / "bronze" / n).read_text(encoding="utf-8") for n in checks.EXPECTED}
        releases = published
    else:
        releases = source.releases()
        if releases == published and not force:
            return "no change: neither publisher has released anything new"
        raw = source.download()

    for warning in checks.responses(raw):
        log(f"warning: {warning}")
    silver, gold, areas = build(raw)
    municipalities = gold["dim_municipality.csv"]
    municipalities = set(municipalities.area_code[municipalities.level == "municipality"])
    try:
        context.check_tables(gold[AREA_FACTS], gold[ECONOMY], municipalities)
        context.check_taxes(gold[TAX_RATES], municipalities)
        if (root / "gold" / TAX_RATES).exists():
            context.compare_taxes(_held(root, TAX_RATES), gold[TAX_RATES])
        if (root / "gold" / AREA_FACTS).exists():
            context.compare(_held(root, AREA_FACTS), gold[AREA_FACTS],
                            _held(root, ECONOMY), gold[ECONOMY])
    except context.Bad as reason:
        raise checks.Refused(str(reason)) from reason

    waiting = None
    try:
        checks.tables({name: gold[name] for name in FACTS}, areas, accept_revisions)
    except checks.Waiting as reason:
        waiting = reason

    texts = {name: _csv(frame) for name, frame in gold.items()}
    revisions = []
    for name in FACTS:
        held = _held(root, name)
        if held is not None:
            new = pd.read_csv(
                pd.io.common.StringIO(texts[name]), dtype={"area_code": str, "property_code": str}
            )
            revisions.append(checks.compare(name, held, new, accept_revisions))
    if waiting:
        return f"waiting: {waiting}; nothing published yet"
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
    return f"published: {rows} rows; {len(revised)} earlier figures revised"


def _manifest(root: Path, raw: dict[str, str], releases: dict) -> str:
    """What each downloaded file is, and when this set was first fetched."""
    files = {n: hashlib.sha256(t.encode("utf-8")).hexdigest() for n, t in sorted(raw.items())}
    path = root / "bronze" / "manifest.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    same = old.get("sha256") == files
    fetched = old["fetched_at"] if same else f"{dt.datetime.now(dt.UTC):%Y-%m-%dT%H:%MZ}"
    return _json({"fetched_at": fetched, "releases": releases, "sha256": files})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--force", action="store_true", help="download even if nothing is new")
    parser.add_argument("--offline", action="store_true", help="rebuild from data/bronze")
    parser.add_argument("--accept-revisions", action="store_true",
                        help="publish although much of the settled history changed")
    parser.add_argument("--data", type=Path, default=housing.DATA, help="data folder")
    options = parser.parse_args(argv)
    signal.signal(signal.SIGALRM, _time_up)
    signal.alarm(TIME_LIMIT)
    try:
        result = run(options.data, extract.Publishers(), options.force, options.offline,
                     options.accept_revisions)
    except checks.Refused as reason:
        log(f"failed: refused, {reason}")
        return 1
    except Exception as error:
        log(f"failed: {type(error).__name__}: {error}")
        return 1
    finally:
        signal.alarm(0)
    log(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
