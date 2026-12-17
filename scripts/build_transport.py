"""Make data/geo/transport.json: Denmark's railway, metro, light-rail and tram lines and stations.

    uv run --with shapely python scripts/build_transport.py [WORKDIR]

Source: OpenStreetMap, © OpenStreetMap contributors, licensed ODbL, read through the Overpass
API. Heritage and industrial tracks and yard and siding tracks are left out. Each station is
placed in its municipality by the outlines in data/geo/municipalities.geojson, and a station that
lies near a station of another mode is marked as a place to change between them. Run it when the
network changes (a new line opens): a few times a year, not with the daily refresh.

The saved Overpass answers go to WORKDIR (default: a temporary folder) so a rerun can reuse them.
"""

import datetime as dt
import json
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import shapely
from shapely import STRtree
from shapely.geometry import LineString, Point, shape
from shapely.ops import linemerge

ROOT = Path(__file__).resolve().parent.parent
OVERPASS = "https://overpass-api.de/api/interpreter"
AREA = '[out:json][timeout:180];area["ISO3166-1"="DK"][admin_level=2]->.dk;'
LINES = AREA + '(way(area.dk)["railway"~"^(rail|subway|light_rail|tram)$"][!"service"][!"disused"];);out geom tags;'
STATIONS = AREA + '(node(area.dk)["railway"~"^(station|halt|tram_stop)$"];);out body;'
HERITAGE = ("veteran", "sporvejshistorisk", "museum", "hobby", "tourism")
LINE_MODE = {"rail": "rail", "light_rail": "light", "tram": "light", "subway": "metro"}
COPENHAGEN = (11.9, 55.5, 12.8, 56.2)  # west, south, east, north: where S-tog runs
NEAR_STATION = 0.004  # degrees, about 400 m: stations of two kinds this close are a place to change
SIMPLIFY = 0.0004  # degrees, about 40 m: enough for a map of the country, and a small file


def fetch(query: str, name: str, work: Path) -> dict:
    saved = work / name
    if not saved.exists():
        request = urllib.request.Request(
            OVERPASS, urllib.parse.urlencode({"data": query}).encode(),
            {"User-Agent": "danish-housing-prices-build/1.0"})
        for attempt in range(4):  # the service is busy at times: 429 and 5xx are tried again, a few times
            try:
                with urllib.request.urlopen(request, timeout=240) as answer:
                    body = answer.read()
                break
            except urllib.error.HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise
                time.sleep(20 * (attempt + 1))
        if b'"elements"' not in body or b'"remark"' in body or not json.loads(body).get("elements"):
            # a remark is a time-out or a cut answer; no element at all is a service that returned nothing
            raise SystemExit(f"{name}: the answer is empty, cut short or timed out; nothing was saved")
        saved.write_bytes(body)
    return json.loads(saved.read_text(encoding="utf-8"))


def heritage(tags: dict) -> bool:
    text = " ".join(str(tags.get(k, "")) for k in ("operator", "usage", "name", "network")).lower()
    return any(word in text for word in HERITAGE)


def lines_by_mode(elements: list) -> dict[str, list]:
    """Every kept way as coordinates, merged where they join and simplified, grouped by mode."""
    parts: dict[str, list] = {m: [] for m in ("rail", "stog", "light", "metro")}
    for way in elements:
        tags = way.get("tags", {})
        if heritage(tags) or tags.get("usage") in ("industrial", "military"):
            continue
        if tags.get("railway") == "rail" and "Letbane" in tags.get("operator", ""):
            mode = "light"
        else:
            mode = LINE_MODE[tags["railway"]]
        points = [(p["lon"], p["lat"]) for p in way.get("geometry", [])]
        if mode == "light" and tags.get("railway") == "light_rail" and points and \
                COPENHAGEN[0] <= points[0][0] <= COPENHAGEN[2] and COPENHAGEN[1] <= points[0][1] <= COPENHAGEN[3]:
            mode = "stog"  # S-tog runs on tracks that OpenStreetMap tags as light rail, as for its stations
        if len(points) > 1:
            parts[mode].append(LineString(points))
    out = {}
    for mode, strings in parts.items():
        joined = shapely.union_all(strings) if strings else LineString()
        merged = joined if joined.geom_type == "LineString" else linemerge(joined)  # linemerge refuses a single line
        pieces = [merged] if merged.geom_type == "LineString" else list(merged.geoms)
        simple = [p.simplify(SIMPLIFY) for p in pieces]
        out[mode] = [[[round(x, 4), round(y, 4)] for x, y in p.coords] for p in simple if len(p.coords) > 1]
    return out


def mode_of(tags: dict, point: Point) -> str:
    """Metro, light rail and tram, S-tog or other railway, from how OpenStreetMap tags the station.

    S-tog stations are tagged as light rail by DSB, the same as the light-rail stations of Aarhus and
    Odense, so a light-rail station inside Greater Copenhagen is taken to be S-tog.
    """
    if tags.get("station") == "subway" or tags.get("subway") == "yes" or tags.get("network") == "Metro":
        return "metro"
    if tags.get("railway") == "tram_stop":
        return "light"
    if tags.get("station") == "light_rail":
        return "stog" if COPENHAGEN[0] <= point.x <= COPENHAGEN[2] and COPENHAGEN[1] <= point.y <= COPENHAGEN[3] \
            else "light"
    return "rail"


def stations(elements: list, towns: list) -> list[dict]:
    outlines = [shape(f["geometry"]) for f in towns]
    town_tree = STRtree(outlines)
    rows: list[dict] = []
    for node in elements:
        tags = node.get("tags", {})
        if heritage(tags) or tags.get("station") in ("miniature", "monorail") or "disused" in tags \
                or not tags.get("name"):
            continue
        point = Point(node["lon"], node["lat"])
        mode = mode_of(tags, point)
        hit = [i for i in town_tree.query(point) if outlines[i].contains(point)]
        if not hit:
            continue
        if any(r["name"] == tags["name"] and r["mode"] == mode and r["point"].distance(point) < NEAR_STATION
               for r in rows):
            continue  # the same station mapped twice (a stop for each direction)
        rows.append({
            "name": tags["name"], "mode": mode, "lat": round(node["lat"], 4), "lon": round(node["lon"], 4),
            "area": str(towns[hit[0]]["id"]), "point": point,
        })
    for row in rows:
        row["change"] = any(o["mode"] != row["mode"] and o["point"].distance(row["point"]) < NEAR_STATION
                            for o in rows)
    return [{k: v for k, v in row.items() if k != "point"}
            for row in sorted(rows, key=lambda r: (r["area"], r["name"], r["mode"]))]


def main() -> None:
    work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="transport_"))
    work.mkdir(parents=True, exist_ok=True)
    towns = json.loads((ROOT / "data" / "geo" / "municipalities.geojson").read_text(encoding="utf-8"))["features"]
    lines = lines_by_mode(fetch(LINES, "lines.json", work)["elements"])
    places = stations(fetch(STATIONS, "stations.json", work)["elements"], towns)
    result = {
        "source": "OpenStreetMap contributors, ODbL, via the Overpass API",
        "built": dt.date.today().isoformat(),
        "lines": lines,
        "stations": places,
    }
    target = ROOT / "data" / "geo" / "transport.json"
    target.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # The date the health check reads: the network is read again every quarter.
    (ROOT / "data" / "reference" / "transport_source.json").write_text(
        json.dumps({"built": result["built"], "source": result["source"]}, indent=1) + "\n", encoding="utf-8")
    kinds = {m: sum(s["mode"] == m for s in places) for m in ("rail", "stog", "metro", "light")}
    print(f"{target.relative_to(ROOT)}: {target.stat().st_size / 1e6:.2f} MB, {len(places)} stations {kinds}, "
          f"{sum(s['change'] for s in places)} where one can change, "
          f"{ {m: len(v) for m, v in lines.items()} } line pieces")


if __name__ == "__main__":
    main()
