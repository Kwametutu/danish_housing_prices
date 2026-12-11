"""Work out how far each address is from the nearest day care and school, by postcode.

    uv run --with osmium --with pyproj --with scipy --with shapely --with pandas \\
        python scripts/build_distances.py denmark-latest.osm.pbf

The extract is Geofabrik's Denmark file of OpenStreetMap
(https://download.geofabrik.de/europe/denmark-latest.osm.pbf). No Danish register of
addresses and day care or school sites with coordinates is open without an account, so
the addresses come from the map, and so do the sites, topped up with the day-care places of
Overture Maps (``scripts/fetch_overture.py``; the rules for which are used are in
``distances.extra_sites``), because the map alone holds under half of the day care in many
rural municipalities. The sources are incomplete, so the script also holds the number of day-care sites it found in each municipality against Statistics
Denmark's count of day-care units (BOERN4); a municipality with fewer than
``MIN_SHARE`` of them gets no day-care distance, because unmapped sites would make every
address look further away than it is. Straight-line distance, in ETRS89 / UTM 32N metres.

Writes, in ``data/reference``:

- ``care_sites.csv``: every site used (kind, name, position, municipality, source);
- ``distances_postcode.csv``: per postcode and kind, the addresses and the mean, median,
  10th and 90th percentile distance in metres, the share within one kilometre, whether
  the figure can be relied on and the date of the map;
- ``distances.csv``: the municipality averages, in the long form of ``environment.csv``;
- ``distances_coverage.csv``: the coverage test, one row per municipality;
- ``distances_source.json``: what the figures were made from.

The source changes slowly, so this is run by hand about once a year, not by the daily job.
The map is ODbL licensed: credit OpenStreetMap contributors where the figures are shown, and
Overture Maps Foundation for the places it adds.
"""

import csv
import hashlib
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

import numpy as np
import osmium
import pandas as pd
import shapely
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import shape
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import distances  # noqa: E402
OUT = ROOT / "data" / "reference"
# Day-care sites found, as a share of Statistics Denmark's day-care units, below which a
# municipality gets no day-care distance. Copenhagen and Aarhus, which are well mapped, score
# 0.75 and 0.92; at 0.5 the main town of Odsherred still had no day care within 2 km.
MIN_SHARE = 0.75
NEAR = 1000  # metres: "within walking distance"

DAYCARE_NAME = re.compile(
    r"børnehave|børnehus|vuggestue|dagtilbud|daginstitution|børneunivers|børnecenter|"
    r"børnegård|integreret institution|integrerede institution", re.I)
SCHOOL_NAME = re.compile(r"skole\b|skolen\b|friskole|realskole|privatskole|\bskule\b|\bschule\b", re.I)
# Sites that call themselves schools but are not where a child goes in the morning.
NOT_BASIC = re.compile(
    r"efterskole|højskole|gymnasium|\bhf\b|\bstx\b|\bhhx\b|\bhtx\b|handels|erhverv|teknisk|"
    r"ungdomsskole|10\. ?klasse|10'eren|\bvuc\b|\bfgu\b|\bsosu\b|musik|dans|kunst|teater|"
    r"sprog|køre|kørelærer|ride|universitet|college|akademi|academy|professionshøjskole|"
    r"kursus|kurser|studie|niels brock|sfo|fritid|dagpleje|vuggestue|børnehave", re.I)
OFFICIAL = "https://api.statbank.dk/v1/data"


class Sites(osmium.SimpleHandler):
    """One pass over the map: address points and day-care and school sites."""

    def __init__(self) -> None:
        super().__init__()
        self.addresses: list[tuple] = []
        self.sites: list[tuple] = []

    def _take(self, tags, lon: float, lat: float) -> None:
        postcode = re.search(r"\d{4}", tags.get("addr:postcode", ""))
        if postcode and "addr:housenumber" in tags:
            self.addresses.append((round(lon, 6), round(lat, 6), postcode.group()))
        name, amenity, building = tags.get("name", ""), tags.get("amenity", ""), tags.get("building", "")
        if amenity in ("kindergarten", "childcare") or building == "kindergarten" \
                or DAYCARE_NAME.search(name):
            self.sites.append(("daycare", name, round(lon, 6), round(lat, 6)))
        elif amenity == "school" or building == "school" or SCHOOL_NAME.search(name):
            if SCHOOL_NAME.search(name) and not NOT_BASIC.search(name):
                self.sites.append(("school", name, round(lon, 6), round(lat, 6)))

    def node(self, n) -> None:
        if n.tags:
            self._take(n.tags, n.location.lon, n.location.lat)

    def way(self, w) -> None:
        tags = w.tags
        if not tags or not (tags.get("amenity") or tags.get("building") or tags.get("name")
                            or "addr:postcode" in tags):
            return
        try:
            points = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]
        except osmium.InvalidLocationError:
            return
        if points:
            self._take(tags, sum(p[0] for p in points) / len(points),
                       sum(p[1] for p in points) / len(points))


def municipality_of(lon: np.ndarray, lat: np.ndarray, polygons, codes: list[str]) -> np.ndarray:
    """The municipality code of each point, or an empty string outside all of them."""
    tree = STRtree(polygons)
    found = np.full(len(lon), "", dtype=object)
    points = shapely.points(lon, lat)
    point, polygon = tree.query(points, predicate="within")
    found[point] = np.asarray(codes, dtype=object)[polygon]
    return found


def add_overture(sites: pd.DataFrame, polygons, codes: list[str]) -> pd.DataFrame:
    """The day-care sites with the Overture places added that the map lacks."""
    found = pd.read_csv(OUT / "overture_daycare.csv")
    to_metres = Transformer.from_crs(4326, 25832, always_xy=True)
    found["x"], found["y"] = to_metres.transform(found.lon.to_numpy(), found.lat.to_numpy())
    found["area_code"] = municipality_of(found.lon.to_numpy(), found.lat.to_numpy(), polygons, codes)
    found = found[found.area_code != ""]
    mapped = sites[sites.kind == "daycare"]
    osm_xy = np.c_[to_metres.transform(mapped.lon.to_numpy(), mapped.lat.to_numpy())]
    extra = distances.extra_sites(osm_xy, found)
    extra = extra.assign(kind="daycare", source="Overture Maps")[
        ["kind", "name", "lon", "lat", "area_code", "source"]]
    extra["name"] = extra.name.fillna("")
    return pd.concat([sites, extra], ignore_index=True)


def official_units() -> pd.Series:
    """Statistics Denmark's count of day-care units in each municipality, newest year.

    A unit is closer to a building than an institution is, which one body may run across
    a dozen addresses; municipalities organise theirs differently, so institutions are not
    comparable between them. Several units can still share a building, so a municipality
    that is fully mapped scores 0.75 to 0.9 (Copenhagen, Aarhus), not 1.
    """
    # The names, not the codes, are what the table offers, so ask for the codes first.
    info = json.load(urllib.request.urlopen(urllib.request.Request(
        "https://api.statbank.dk/v1/tableinfo", json.dumps(
            {"table": "BOERN4", "lang": "en", "format": "JSON"}).encode(),
        {"Content-Type": "application/json"}), timeout=60))
    code = {v["id"]: {x["text"]: x["id"] for x in v["values"]} for v in info["variables"]}
    body = json.dumps({"table": "BOERN4", "format": "CSV", "lang": "en", "variables": [
        {"code": "BLSTKOM", "values": ["*"]},
        {"code": "PASTIL", "values": [code["PASTIL"]["Day nursery at unit level"]]},
        {"code": "EJERFORM", "values": [code["EJERFORM"]["All type of ownership"]]},
        {"code": "Tid", "values": [info["variables"][-1]["values"][-1]["id"]]}]})
    text = urllib.request.urlopen(urllib.request.Request(
        OFFICIAL, body.encode(), {"Content-Type": "application/json"}), timeout=60).read()
    table = pd.read_csv(io.BytesIO(text), sep=";", encoding="utf-8-sig")
    table = table[table.BLSTKOM != "All Denmark"]
    return table.set_index("BLSTKOM").INDHOLD.astype(float)


def spelling(name: str) -> str:
    return name.lower().replace("å", "aa").replace("æ", "ae").replace("ø", "oe")


def main(extract: Path) -> None:
    towns = pd.read_csv(ROOT / "data" / "gold" / "dim_municipality.csv", dtype=str)
    towns = towns[towns.level == "municipality"].set_index("area_name").area_code
    by_spelling = {spelling(name): code for name, code in towns.items()}
    features = json.loads((ROOT / "data" / "geo" / "municipalities.geojson").read_text())["features"]
    codes = [towns[f["properties"]["name"]] for f in features]
    polygons = [shape(f["geometry"]) for f in features]

    reader = osmium.io.Reader(str(extract))
    stamp = reader.header().get("osmosis_replication_timestamp") or ""
    reader.close()
    handler = Sites()
    handler.apply_file(str(extract), locations=True)
    addresses = pd.DataFrame(handler.addresses, columns=["lon", "lat", "postcode"])
    sites = pd.DataFrame(handler.sites, columns=["kind", "name", "lon", "lat"])
    # A building and the point inside it are one site: names within about 70 m are one.
    sites["key"] = (sites.kind + "|" + sites.name.str.lower() + "|" + sites.lon.round(3).astype(str)
                    + "|" + sites.lat.round(3).astype(str))
    sites = sites.drop_duplicates("key").drop(columns="key")
    sites["area_code"] = municipality_of(sites.lon.to_numpy(), sites.lat.to_numpy(), polygons, codes)
    sites["source"] = "OpenStreetMap"
    sites = add_overture(sites, polygons, codes)
    addresses["area_code"] = municipality_of(
        addresses.lon.to_numpy(), addresses.lat.to_numpy(), polygons, codes)

    # How much of the day care is on the map, against the official count.
    official = official_units()
    official.index = [by_spelling[spelling(n)] for n in official.index]
    coverage = pd.DataFrame({"official_units": official})
    coverage["daycare_sites"] = sites[sites.kind == "daycare"].groupby("area_code").size()
    coverage["school_sites"] = sites[sites.kind == "school"].groupby("area_code").size()
    coverage = coverage.reindex(sorted(towns.values)).fillna(0)
    coverage["daycare_share"] = (coverage.daycare_sites / coverage.official_units).round(3)
    coverage["daycare_reliable"] = coverage.daycare_share >= MIN_SHARE

    # Nearest site of each kind to every address.
    to_metres = Transformer.from_crs(4326, 25832, always_xy=True)
    where = np.c_[to_metres.transform(addresses.lon.to_numpy(), addresses.lat.to_numpy())]
    for kind in ("daycare", "school"):
        part = sites[sites.kind == kind]
        there = np.c_[to_metres.transform(part.lon.to_numpy(), part.lat.to_numpy())]
        addresses[kind] = cKDTree(there).query(where, k=1)[0]

    # Postcodes: every address in them, wherever it lies; reliability follows the
    # municipality most of the addresses are in.
    home = addresses[addresses.area_code != ""].groupby("postcode").area_code.agg(
        lambda s: s.value_counts().index[0])
    reliable = coverage.daycare_reliable
    postcodes = distances.summarise(addresses, home, reliable, stamp[:10])

    # Municipality averages: the average resident, not the average address. Holiday homes
    # are addresses nobody lives at, and in some coastal municipalities they outnumber
    # homes, so each postcode's mean counts as many times as it has residents.
    weights = pd.read_csv(ROOT / "data" / "gold" / "dim_postcode.csv",
                          dtype={"postcode": str, "area_code": str})
    year = (stamp or "0000")[:4]
    averages = []
    for kind, indicator in (("daycare", "daycare_distance"), ("school", "school_distance")):
        value = distances.resident_average(postcodes, weights, kind)
        if kind == "daycare":
            value = value[value.index.map(reliable)]
        averages.append(pd.DataFrame({"area_code": value.index, "indicator": indicator,
                                      "period": year, "value": value.round(3).to_numpy()}))
    averages = pd.concat(averages, ignore_index=True).sort_values(["indicator", "area_code"])

    OUT.mkdir(parents=True, exist_ok=True)
    sites.sort_values(["kind", "area_code", "name", "lon"]).to_csv(
        OUT / "care_sites.csv", index=False, quoting=csv.QUOTE_MINIMAL)
    postcodes.to_csv(OUT / "distances_postcode.csv", index=False)
    averages.to_csv(OUT / "distances.csv", index=False)
    coverage.rename_axis("area_code").reset_index().to_csv(OUT / "distances_coverage.csv", index=False)
    (OUT / "distances_source.json").write_text(json.dumps({
        "source": "OpenStreetMap contributors, Geofabrik extract of Denmark (ODbL); day care also "
                  "from Overture Maps Foundation places, release " + json.loads(
                      (OUT / "overture_source.json").read_text())["release"],
        "daycare_sites_openstreetmap": int(((sites.kind == "daycare") & (sites.source == "OpenStreetMap")).sum()),
        "extract_file": extract.name,
        "extract_timestamp": stamp,
        "extract_sha256": hashlib.sha256(extract.read_bytes()).hexdigest(),
        "addresses": len(addresses), "daycare_sites": int((sites.kind == "daycare").sum()),
        "school_sites": int((sites.kind == "school").sum()),
        "official_daycare_units": int(official.sum()),
        "min_share": MIN_SHARE,
        "municipalities_without_daycare_distance": int((~coverage.daycare_reliable).sum()),
    }, indent=2) + "\n")
    print(json.loads((OUT / "distances_source.json").read_text()))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
