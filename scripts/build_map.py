"""Make data/geo/municipalities.geojson, the outlines the map draws. Run only if areas change.

    uv run --with geopandas python scripts/build_map.py WORKDIR

Source: municipal borders from OpenStreetMap (© OpenStreetMap contributors, licensed
ODbL), fetched through its Nominatim lookup service; Wikidata (CC0) says which
OpenStreetMap record holds each municipality code. The areas they enclose are held
against Statistics Denmark's in build_environment.py.
"""

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely
from shapely.geometry import MultiPolygon, mapping, shape

ROOT = Path(__file__).resolve().parent.parent
WIKIDATA = "https://query.wikidata.org/sparql"
# Each current Danish municipality's code (P1168) and OpenStreetMap relation (P402).
QUERY = ("SELECT ?code ?osm WHERE { ?m wdt:P1168 ?code ; wdt:P402 ?osm . "
         "FILTER NOT EXISTS { ?m wdt:P576 ?ended } }")
NOMINATIM = "https://nominatim.openstreetmap.org/lookup"
AT_ONCE = 50  # the most records one Nominatim request may name
METRIC = "EPSG:25832"  # metres, the Danish standard
SMOOTH = 150  # metres: enough detail for the map, and a small file
SPECK = 250_000  # m²: islets smaller than this are not drawn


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


def municipalities() -> pd.Series:
    """The municipalities shown: code -> name."""
    towns = pd.read_csv(ROOT / "data/gold/dim_municipality.csv", dtype=str)
    return towns[towns.level == "municipality"].set_index("area_code").area_name


def ask(url: str, wanted: dict) -> object:
    """One request, tried again if the public service is busy."""
    request = urllib.request.Request(
        f"{url}?{urllib.parse.urlencode(wanted)}",
        headers={"User-Agent": "housing-dashboard/1.0", "Accept": "application/json"})
    for pause in (10, 30, 90, None):
        try:
            with urllib.request.urlopen(request, timeout=300) as answer:
                return json.loads(answer.read())
        except (OSError, ValueError) as error:  # ValueError: an error page, not data
            if pause is None:
                raise SystemExit(f"{url} did not answer: {error}") from error
            print(f"{url}: {error}; trying again in {pause} s", flush=True)
            time.sleep(pause)


def download() -> dict:
    """Municipality code -> its outline as GeoJSON."""
    rows = ask(WIKIDATA, {"query": QUERY, "format": "json"})["results"]["bindings"]
    code_of = {r["osm"]["value"]: r["code"]["value"].lstrip("0") for r in rows}
    ids, found = list(code_of), {}
    for start in range(0, len(ids), AT_ONCE):
        named = ",".join("R" + i for i in ids[start:start + AT_ONCE])
        for record in ask(NOMINATIM, {"osm_ids": named, "format": "json", "polygon_geojson": 1}):
            found[code_of[str(record["osm_id"])]] = record["geojson"]
        time.sleep(2)  # the service asks for no more than one request a second
    return found


def boundaries(work: Path) -> gpd.GeoDataFrame:
    """Each municipality shown, in metres, indexed by its code. Downloads once into ``work``."""
    work.mkdir(parents=True, exist_ok=True)
    held = work / "outlines.json"
    wanted = municipalities()
    if not held.exists():
        found = download()
        missing = sorted(set(wanted.index) - set(found))
        if missing:
            raise SystemExit(f"no outline for areas {missing}")
        held.write_text(json.dumps(found), encoding="utf-8")
    found = json.loads(held.read_text(encoding="utf-8"))
    return gpd.GeoDataFrame(
        geometry=[shape(found[c]).buffer(0) for c in wanted.index], index=wanted.index, crs=4326
    ).to_crs(METRIC)


def main(work: Path) -> None:
    shapes = boundaries(work)
    names = municipalities()
    # Simplified together, so that neighbours still share one border.
    simple = shapely.coverage_simplify(shapes.geometry.values, SMOOTH)
    features = []
    for code, geometry in zip(shapes.index, simple):
        parts = list(getattr(geometry, "geoms", [geometry]))
        biggest = max(parts, key=lambda p: p.area)
        kept = MultiPolygon([p for p in parts if p.area >= SPECK or p is biggest])
        degrees = gpd.GeoSeries([kept], crs=METRIC).to_crs(4326).iloc[0]
        drawn = json.loads(json.dumps(mapping(degrees)))
        features.append({
            "type": "Feature",
            "id": code,
            "properties": {"name": names[code]},
            "geometry": {"type": drawn["type"], "coordinates": rounded(wound(drawn))},
        })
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
        raise SystemExit("give a folder to keep the download in")
    main(Path(sys.argv[1]))
