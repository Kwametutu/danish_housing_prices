"""Make data/geo/municipalities.geojson, the outlines the map draws. Run only if areas change.

    uv run --with geopandas python scripts/build_map.py WORKDIR

Source: municipal borders from OpenStreetMap (© OpenStreetMap contributors, licensed
ODbL), fetched through the public Overpass service. The areas they enclose match
Statistics Denmark's to within a third of a per cent for the typical municipality.
"""

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely
from shapely.geometry import LineString, MultiPolygon, mapping
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parent.parent
OVERPASS = "https://overpass-api.de/api/interpreter"
QUERY = ('[out:json][timeout:240];area["ISO3166-1"="DK"]["admin_level"="2"]->.dk;'
         'relation(area.dk)["boundary"="administrative"]["admin_level"="7"];out geom;')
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


def boundaries(work: Path) -> gpd.GeoDataFrame:
    """Each municipality shown, in metres, indexed by its code. Downloads once into ``work``."""
    work.mkdir(parents=True, exist_ok=True)
    held = work / "osm.json"
    if not held.exists():
        request = urllib.request.Request(
            OVERPASS, urllib.parse.urlencode({"data": QUERY}).encode(),
            headers={"User-Agent": "housing-dashboard"})
        with urllib.request.urlopen(request, timeout=300) as answer:
            held.write_bytes(answer.read())

    def area(relation, role):
        lines = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
                 for m in relation["members"]
                 if m["type"] == "way" and m.get("role") == role and len(m.get("geometry", [])) > 1]
        return unary_union(list(polygonize(unary_union(lines)))) if lines else None

    found = {}
    for relation in json.loads(held.read_text(encoding="utf-8"))["elements"]:
        code = relation.get("tags", {}).get("ref", "").lstrip("0")
        outer, inner = area(relation, "outer"), area(relation, "inner")
        if code and outer is not None and not outer.is_empty:
            found[code] = outer if inner is None else outer.difference(inner)
    wanted = municipalities()
    missing = sorted(set(wanted.index) - set(found))
    if missing:
        raise SystemExit(f"no outline for areas {missing}")
    return gpd.GeoDataFrame(
        geometry=[found[c] for c in wanted.index], index=wanted.index, crs=4326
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
        shape = json.loads(json.dumps(mapping(degrees)))
        features.append({
            "type": "Feature",
            "id": code,
            "properties": {"name": names[code]},
            "geometry": {"type": shape["type"], "coordinates": rounded(wound(shape))},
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
