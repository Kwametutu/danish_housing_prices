"""Fetch Overture Maps' day-care places for Denmark, for ``build_distances.py``.

    uv run --with duckdb python scripts/fetch_overture.py [--release 2026-12-16.0]

Overture Maps Foundation publishes a places layer (Meta, Microsoft, Foursquare and others)
as open files that need no account (https://docs.overturemaps.org/guides/places/). The
OpenStreetMap map alone holds under half of Statistics Denmark's day-care units in many
rural municipalities; the two sources together hold about as many as the official count.
The release is pinned (``RELEASE``, or ``--release``, which ``reference_jobs.py`` sets to the newest in
Overture's catalogue), so the same release gives the same file. Writes
``data/reference/overture_daycare.csv`` (every candidate; the rules that decide which are
used are in ``distances.extra_sites``) and ``overture_source.json``. Licences of the records:
CDLA-Permissive-2.0 and Apache-2.0; credit Overture Maps Foundation where figures are shown.
"""

import argparse
import json
from pathlib import Path

import duckdb

RELEASE = "2026-11-18.0"
OUT = Path(__file__).resolve().parent.parent / "data" / "reference"
CATEGORIES = ("preschool", "child_care_and_day_care", "day_care_preschool", "kindergarten")
BOX = (8.0, 54.5, 15.3, 57.8)  # Denmark and a margin; the build keeps points inside a municipality


def main(release: str = RELEASE) -> None:
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region='us-west-2';")
    source = f"s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
    found = con.execute(f"""
        SELECT id, names.primary AS name, taxonomy.primary AS category,
               round(confidence, 3) AS confidence, operating_status AS status,
               round(ST_X(geometry), 6) AS lon, round(ST_Y(geometry), 6) AS lat,
               sources[1].dataset AS dataset
        FROM read_parquet('{source}', hive_partitioning=1)
        WHERE bbox.xmin BETWEEN {BOX[0]} AND {BOX[2]} AND bbox.ymin BETWEEN {BOX[1]} AND {BOX[3]}
          AND taxonomy.primary IN {CATEGORIES}
        ORDER BY id""").df()
    if not len(found):
        raise SystemExit(f"release {release} holds no day-care places for Denmark: the layout may have changed")
    OUT.mkdir(parents=True, exist_ok=True)
    found.to_csv(OUT / "overture_daycare.csv", index=False)
    (OUT / "overture_source.json").write_text(json.dumps({
        "source": "Overture Maps Foundation places",
        "release": release,
        "licence": "CDLA-Permissive-2.0 and Apache-2.0 (per record)",
        "categories": list(CATEGORIES),
        "rows": len(found),
    }, indent=2) + "\n")
    print(len(found), "places, release", release)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", default=RELEASE, help="an Overture release such as 2026-12-16.0")
    main(parser.parse_args().release)
