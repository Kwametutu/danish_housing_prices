"""Fetch Overture Maps' day-care places for Denmark, for ``build_distances.py``.

    uv run --with duckdb python scripts/fetch_overture.py

Overture Maps Foundation publishes a places layer (Meta, Microsoft, Foursquare and others)
as open files that need no account (https://docs.overturemaps.org/guides/places/). The
OpenStreetMap map alone holds under half of Statistics Denmark's day-care units in many
rural municipalities; the two sources together hold about as many as the official count.
The release is pinned, so the same release gives the same file. Writes
``data/reference/overture_daycare.csv`` (every candidate; the rules that decide which are
used are in ``distances.extra_sites``) and ``overture_source.json``. Licences of the records:
CDLA-Permissive-2.0 and Apache-2.0; credit Overture Maps Foundation where figures are shown.
"""

import json
from pathlib import Path

import duckdb

RELEASE = "2026-11-18.0"
OUT = Path(__file__).resolve().parent.parent / "data" / "reference"
CATEGORIES = ("preschool", "child_care_and_day_care", "day_care_preschool", "kindergarten")
BOX = (8.0, 54.5, 15.3, 57.8)  # Denmark and a margin; the build keeps points inside a municipality


def main() -> None:
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region='us-west-2';")
    source = f"s3://overturemaps-us-west-2/release/{RELEASE}/theme=places/type=place/*"
    found = con.execute(f"""
        SELECT id, names.primary AS name, taxonomy.primary AS category,
               round(confidence, 3) AS confidence, operating_status AS status,
               round(ST_X(geometry), 6) AS lon, round(ST_Y(geometry), 6) AS lat,
               sources[1].dataset AS dataset
        FROM read_parquet('{source}', hive_partitioning=1)
        WHERE bbox.xmin BETWEEN {BOX[0]} AND {BOX[2]} AND bbox.ymin BETWEEN {BOX[1]} AND {BOX[3]}
          AND taxonomy.primary IN {CATEGORIES}
        ORDER BY id""").df()
    OUT.mkdir(parents=True, exist_ok=True)
    found.to_csv(OUT / "overture_daycare.csv", index=False)
    (OUT / "overture_source.json").write_text(json.dumps({
        "source": "Overture Maps Foundation places",
        "release": RELEASE,
        "licence": "CDLA-Permissive-2.0 and Apache-2.0 (per record)",
        "categories": list(CATEGORIES),
        "rows": len(found),
    }, indent=2) + "\n")
    print(len(found), "places, release", RELEASE)


if __name__ == "__main__":
    main()
