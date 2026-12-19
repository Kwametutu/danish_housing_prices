"""Fetch Climate TRACE's estimates for every municipality and write them by sector.

    uv run python scripts/build_climate_trace.py && uv run python pipeline.py --offline

Writes ``data/reference/climate_trace.csv`` (municipality, year, sector, tonnes of CO2e over 100 years) and
``climate_trace_source.json`` (data version and date retrieved). Climate TRACE revises its history with
each monthly release, so a rebuild can move earlier years; read the difference before committing it.
It stops, writing nothing, unless every municipality answers for every year with all twelve months.
"""

import csv
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import emissions  # noqa: E402
import extract  # noqa: E402

API = "https://api.climatetrace.org/v7"
AGENT = {"User-Agent": "danish-housing-prices-refresh/1.0"}
REGIONS = [f"DNK.{n}_1" for n in range(1, 6)]
# Christiansø is run by the Ministry of Defence and is no municipality.
NOT_MUNICIPALITIES = {"christiansø"}
SPELLING = {"københavn": "copenhagen", "århus": "aarhus", "vesthimmerlands": "vesthimmerland"}


def get(path: str):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers=AGENT), timeout=90,
                                        context=extract.trusted()) as answer:
                return json.loads(answer.read())
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == 4:
                raise SystemExit(f"Climate TRACE did not answer {path}: {error}") from error
            time.sleep(5 * (attempt + 1))


def _plain(name: str) -> str:
    name = name.lower().removesuffix(" municipality").replace("-", " ").strip()
    return SPELLING.get(name, name)


def match(areas: list[dict], dim: pd.DataFrame) -> dict[str, str]:
    """Climate TRACE's area id -> municipality code; every municipality exactly once."""
    towns = dim[dim.level == "municipality"]
    codes = {_plain(name): code for code, name in zip(towns.area_code, towns.area_name)}
    found = {a["id"]: codes.get(_plain(a["name"])) for a in areas if _plain(a["name"]) not in NOT_MUNICIPALITIES}
    unknown = sorted(a["name"] for a in areas if a["id"] in found and found[a["id"]] is None)
    lacking = sorted(set(codes.values()) - set(found.values()))
    if unknown or lacking or len(found) != len(set(found.values())):
        raise SystemExit(f"the areas do not match the municipalities: unknown {unknown}, lacking {lacking}")
    return found


def rows(code: str, year: int, answer: dict) -> list[tuple[str, int, str, float]]:
    """The sectors of one municipality and year; a year short of a month is not a year."""
    months = sorted(point["month"] for point in answer["totals"]["timeseries"])
    if months != list(range(1, 13)):
        raise SystemExit(f"{code} {year}: {len(months)} months, not twelve")
    return [(code, year, s["sector"], tonnes) for s in answer["sectors"]["summaries"]
            if (tonnes := round(s["emissionsQuantity"], 1))]


def main() -> None:
    dim = pd.read_csv(ROOT / "data/gold/dim_municipality.csv", dtype={"area_code": str})
    codes = match([a for region in REGIONS for a in get(f"/admins/{region}/subdivisions")], dim)
    release = get("/metadata")
    jobs = [(area, year) for area in codes for year in emissions.YEARS]
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(
            lambda job: get(f"/sources/emissions?gadmId={job[0]}&year={job[1]}&gas=co2e_100yr"), jobs))
    found = sorted(row for (area, year), answer in zip(jobs, answers) for row in rows(codes[area], year, answer))
    if get("/metadata")["dataVersion"] != release["dataVersion"]:
        raise SystemExit("Climate TRACE released new data during the download; run again")
    folder = ROOT / "data/reference"
    with open(folder / emissions.FILE, "w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["area_code", "year", "sector", "tonnes"])
        writer.writerows(found)
    source = {"data_version": release["dataVersion"], "release_date": release["releaseDate"],
              "retrieved": dt.date.today().isoformat(), "gas": "co2e_100yr", "licence": "CC BY 4.0",
              "publisher": "Climate TRACE", "url": "https://climatetrace.org"}
    (folder / emissions.SOURCE_FILE).write_text(json.dumps(source, indent=1) + "\n", encoding="utf-8")
    print(f"{len(found):,} rows, {len(codes)} municipalities, data {release['dataVersion']}")


if __name__ == "__main__":
    main()
