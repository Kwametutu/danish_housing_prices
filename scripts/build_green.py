"""Make data/geo/green/<code>.json and data/reference/green_shares.csv: forest, heath, lakes and beaches.

    uv run --with shapely python scripts/build_green.py [WORKDIR]

Source: OpenStreetMap, © OpenStreetMap contributors, licensed ODbL, read through the Overpass API.
Each feature is clipped to its municipality (data/geo/municipalities.geojson), small ones are
dropped (a map of a municipality cannot show them, and they would swell the files), and the rest is
simplified to about 20 m. The share of each municipality's land that each kind covers is measured
on the merged shapes, so that two overlapping mapped features are not counted twice. Beaches are
measured in kilometres of shore: the long side of each stretch, with stretches within 50 m
merged. Run it once or twice a year; OpenStreetMap changes slowly for these.

The saved Overpass answers go to WORKDIR (default: a temporary folder) so a rerun can reuse them.
"""

import csv
import datetime as dt
import json
import math
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import shapely
from shapely import STRtree
from shapely.geometry import LineString, MultiPolygon, Polygon, mapping, shape
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parent.parent
SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter"]  # tried in turn when one is at capacity
# kind -> (tag filter, smallest shape kept in hectares). Beaches are all kept.
KINDS = {
    "forest": ('["natural"="wood"]', '["landuse"="forest"]', 3.0),
    "heath": ('["natural"="heath"]', None, 3.0),
    "lake": ('["natural"="water"]["water"~"^(lake|reservoir)$"]["name"]', None, 5.0),  # named: ponds are not
    "beach": ('["natural"="beach"]', None, 0.0),
}
TILES = [(lat, lon, lat + 1.1, lon + 2.5) for lat in (54.5, 55.6, 56.7) for lon in (8.0, 10.5, 13.0)]
TILES = [tile for number, tile in enumerate(TILES) if number not in (5, 8)]  # only Sweden and open sea
TILE_NUMBERS = [number for number in range(9) if number not in (5, 8)]  # the saved files keep the first numbering
SIMPLIFY = 0.0002  # degrees, about 20 m
HECTARE = 10_000.0


class NoAnswer(Exception):
    """Every server failed for this request: it is probably too big, so the caller asks for smaller pieces."""


def fetch(query: str, name: str, work: Path, attempts: int = 9) -> dict:
    saved = work / name
    if not saved.exists():
        for attempt in range(attempts):  # the services are busy at times: 429 and 5xx are tried again on the next server
            request = urllib.request.Request(
                SERVERS[attempt % len(SERVERS)], urllib.parse.urlencode({"data": query}).encode(),
                {"User-Agent": "danish-housing-prices-build/1.0"})
            try:
                with urllib.request.urlopen(request, timeout=300) as answer:
                    body = answer.read()
                if b'"elements"' in body and b'"remark"' not in body:  # a remark is a time-out or a cut answer
                    break
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as error:
                code = getattr(error, "code", None)
                if code is not None and code not in (429, 500, 502, 503, 504):
                    raise
            if attempt == attempts - 1:
                raise NoAnswer(f"{name}: no server answered")
            time.sleep(20 * (attempt + 1))
        saved.write_bytes(body)
        time.sleep(5)  # be polite to a shared service
    return json.loads(saved.read_text(encoding="utf-8"))


def metres(lat: float) -> tuple[float, float]:
    """Metres in one degree of longitude and of latitude at this latitude."""
    return 111_320.0 * math.cos(math.radians(lat)), 110_540.0


def hectares(geometry) -> float:
    if geometry.is_empty:
        return 0.0
    east, north = metres(geometry.centroid.y)
    return geometry.area * east * north / HECTARE


def ring_polygons(members: list[dict]) -> list[Polygon]:
    """The polygons a multipolygon relation draws: outer rings with their inner rings cut out."""
    def lines(role):
        return [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
                for m in members if m.get("role") == role and len(m.get("geometry", [])) > 1]
    outer = list(polygonize(unary_union(lines("outer")))) if lines("outer") else []
    inner = list(polygonize(unary_union(lines("inner")))) if lines("inner") else []
    holes = unary_union(inner) if inner else None
    return [p.difference(holes) if holes is not None else p for p in outer]


def element_shape(element: dict, kind: str):
    """A way or a relation as a shapely shape, or None when it cannot be drawn."""
    try:
        if element["type"] == "way":
            points = [(p["lon"], p["lat"]) for p in element.get("geometry", [])]
            if len(points) < 2:
                return None
            if kind == "beach" and points[0] != points[-1]:
                return LineString(points)
            if len(points) < 4 or points[0] != points[-1]:
                return None
            return Polygon(points).buffer(0)
        parts = ring_polygons(element.get("members", []))
        return unary_union(parts) if parts else None
    except (ValueError, shapely.errors.GEOSException):
        return None


def read_kind(kind: str, work: Path) -> list:
    """Every shape of one kind, once, whichever tile it came from."""
    way_filter, extra, smallest = KINDS[kind]
    seen, shapes = set(), []

    def ask(south, west, north, east, name, depth=0):
        """The elements in a box; a box too big for the servers is cut into four and asked again."""
        box = f"({south},{west},{north},{east})"
        body = "".join(f"{what}{flt}{box};" for flt in (way_filter, extra) if flt for what in ("way", "relation"))
        try:
            return fetch(f"[out:json][timeout:240];({body});out geom;", f"{name}.json", work,
                         attempts=3 if depth < 3 else 9)["elements"]
        except NoAnswer:
            if depth >= 3:
                raise
            middle_lat, middle_lon = (south + north) / 2, (west + east) / 2
            pieces = [(south, west, middle_lat, middle_lon), (south, middle_lon, middle_lat, east),
                      (middle_lat, west, north, middle_lon), (middle_lat, middle_lon, north, east)]
            return [e for k, piece in enumerate(pieces) for e in ask(*piece, f"{name}_{k}", depth + 1)]

    for number, (south, west, north, east) in zip(TILE_NUMBERS, TILES):
        for element in ask(south, west, north, east, f"{kind}_{number}"):
            key = (element["type"], element["id"])
            if key in seen:
                continue
            seen.add(key)
            geometry = element_shape(element, kind)
            if geometry is None or geometry.is_empty:
                continue
            if kind != "beach" and hectares(geometry) < smallest:
                continue
            shapes.append(geometry)
    return shapes


def beach_km(geometry) -> float:
    """Kilometres of shore: the long side of each stretch, stretches within 50 m counted once."""
    if geometry.is_empty:
        return 0.0
    east, north = metres(geometry.centroid.y)
    near = unary_union([g.buffer(50 / east) for g in (geometry.geoms if hasattr(geometry, "geoms") else [geometry])])
    total = 0.0
    for blob in (near.geoms if hasattr(near, "geoms") else [near]):
        box = blob.minimum_rotated_rectangle
        corners = list(box.exterior.coords)
        sides = [math.hypot((corners[i + 1][0] - corners[i][0]) * east, (corners[i + 1][1] - corners[i][1]) * north)
                 for i in range(2)]
        total += max(max(sides) - 100.0, 0.0)  # the 50 m growth at each end is taken off again
    return total / 1000.0


def pieces(geometry):
    return list(geometry.geoms) if hasattr(geometry, "geoms") else [geometry]


def main() -> None:
    work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="green_"))
    work.mkdir(parents=True, exist_ok=True)
    towns = json.loads((ROOT / "data/geo/municipalities.geojson").read_text(encoding="utf-8"))["features"]
    outlines = {f["id"]: shape(f["geometry"]).buffer(0) for f in towns}
    codes = sorted(outlines)
    tree = STRtree([outlines[c] for c in codes])

    per_town: dict[str, list] = {c: [] for c in codes}
    shares: dict[str, dict] = {c: {} for c in codes}
    land = {c: hectares(outlines[c]) for c in codes}
    for kind in KINDS:
        found = read_kind(kind, work)
        print(f"{kind}: {len(found)} shapes read")
        if not found:  # Denmark has forest, heath, lakes and beaches: no shape means the service returned nothing
            raise SystemExit(f"{kind}: no shape was read; nothing was written")
        index = STRtree(found)
        for code in codes:
            outline = outlines[code]
            hits = [found[i] for i in index.query(outline)]
            clipped = [g.intersection(outline) for g in hits]
            clipped = [g for g in clipped if not g.is_empty]
            if not clipped:
                shares[code][kind] = 0.0
                continue
            merged = unary_union(clipped)
            if kind == "beach":
                shares[code][kind] = round(beach_km(merged), 1)
            else:
                shares[code][kind] = round(100 * hectares(merged) / land[code], 1)
            for part in pieces(merged):
                if kind == "beach":
                    part = part.buffer(0.00012) if part.geom_type in ("LineString", "MultiLineString") else part
                    part = part.simplify(SIMPLIFY / 2)
                else:
                    part = part.simplify(SIMPLIFY)
                    if hectares(part) < KINDS[kind][2]:
                        continue
                if part.is_empty or part.geom_type not in ("Polygon", "MultiPolygon"):
                    continue
                per_town[code].append({"type": "Feature", "properties": {"layer": kind},
                                       "geometry": json.loads(json.dumps(mapping(part), default=list))})

    def rounded(value):
        return [rounded(v) for v in value] if isinstance(value, (list, tuple)) else round(value, 4)

    target = ROOT / "data/geo/green"
    target.mkdir(parents=True, exist_ok=True)
    for code, features in per_town.items():
        for f in features:
            f["geometry"]["coordinates"] = rounded(f["geometry"]["coordinates"])
        (target / f"{code}.json").write_text(
            json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")), encoding="utf-8")
    with open(ROOT / "data/reference/green_shares.csv", "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(["area_code", "forest", "heath", "lake", "beach_km"])
        for code in codes:
            s = shares[code]
            out.writerow([code, s["forest"], s["heath"], s["lake"], s["beach"]])
    (ROOT / "data/reference/green_source.json").write_text(json.dumps({
        "built": dt.date.today().isoformat(),
        "source": "OpenStreetMap contributors (ODbL), via the Overpass API",
        "kept": {k: (f"{v[2]} ha and larger" if v[2] else "all") + (", named only" if k == "lake" else "")
                 for k, v in KINDS.items()},
    }, indent=1), encoding="utf-8")
    size = sum(p.stat().st_size for p in target.glob("*.json")) / 1e6
    print(f"{len(codes)} municipalities written, {size:.1f} MB")


if __name__ == "__main__":
    main()
