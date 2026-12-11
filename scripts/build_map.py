"""Make data/geo/municipalities.geojson, the outlines the map draws. Run only if areas change.

Source: geoBoundaries (www.geoboundaries.org), Denmark ADM2, 2018, from Wikimedia Commons,
public domain. Municipal borders have not changed since the 2007 reform.

Download the file named in URL below, then:

    uv run python scripts/build_map.py path/to/downloaded.geojson
"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SPELLED = {"Nordfyn": "Nordfyns"}  # the map file's spelling -> ours
URL = (
    "https://www.geoboundaries.org/data/snapshots/"
    "1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/"
    "gbOpen/DNK/ADM2/geoBoundaries-DNK-ADM2_simplified.geojson"
)


def rounded(value):
    """Four decimals is about ten metres: plenty for this map, and a third smaller."""
    return [rounded(v) for v in value] if isinstance(value, list) else round(value, 4)


def turns_clockwise(ring: list) -> bool:
    return sum((b[0] - a[0]) * (b[1] + a[1]) for a, b in zip(ring, ring[1:] + ring[:1])) > 0


def wound(geometry: dict) -> list:
    """The map library reads an outline's direction: outer rings clockwise, holes the
    other way. The wrong way round, one municipality is painted over the whole map."""
    polygons = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    fixed = [
        [ring if turns_clockwise(ring) == (n == 0) else ring[::-1] for n, ring in enumerate(polygon)]
        for polygon in polygons
    ]
    return fixed[0] if geometry["type"] == "Polygon" else fixed


def main(downloaded: str) -> None:
    shapes = json.loads(Path(downloaded).read_text(encoding="utf-8"))["features"]
    towns = pd.read_csv(ROOT / "data/gold/dim_municipality.csv", dtype=str)
    codes = dict(zip(*[towns[towns.level == "municipality"][c] for c in ("area_name", "area_code")]))
    for shape in shapes:
        name = shape["properties"]["shapeName"]
        shape["properties"]["shapeName"] = SPELLED.get(name, name)
    features = [
        {
            "type": "Feature",
            "id": codes[s["properties"]["shapeName"]],
            "properties": {"name": s["properties"]["shapeName"]},
            "geometry": {"type": s["geometry"]["type"],
                         "coordinates": rounded(wound(s["geometry"]))},
        }
        for s in shapes
        if s["properties"]["shapeName"] in codes
    ]
    missing = set(codes.values()) - {f["id"] for f in features}
    if missing:
        raise SystemExit(f"no outline for areas {sorted(missing)}")
    path = ROOT / "data/geo/municipalities.geojson"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": sorted(features, key=lambda f: f["id"])},
                   ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"{len(features)} outlines, {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"give the downloaded file; it comes from {URL}")
    main(sys.argv[1])
