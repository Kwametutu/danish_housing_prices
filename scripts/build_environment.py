"""Make the nature, air and flood figures and the map layers of each municipality.

    uv run --with geopandas --with pyogrio python scripts/build_environment.py WORKDIR

Writes ``data/reference/environment.csv`` (one row per area and measure) and
``data/geo/nature/<code>.json`` (what the map of one municipality draws). These
sources change once a year or less, so this is run by hand, not by the daily job;
downloads are kept in WORKDIR and not fetched twice. All sources are open and need no
account:

- Natura 2000, conservation orders: Danmarks Miljøportal (CC0)
- Bathing water: Danmarks Miljøportal, PULS (CC0)
- Fine particles: DCE, Aarhus University, through Danmarks Miljøportal (CC BY 4.0)
- Sea flood hazard: the state's draft planning maps (Klimadatastyrelsen's server, CC BY 4.0)
- Municipal borders: OpenStreetMap contributors (ODbL), see build_map.py
"""

import datetime as dt
import datetime as dt
import ftplib
import io
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box, mapping
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import environment  # noqa: E402
from build_map import METRIC, boundaries, rounded, wound  # noqa: E402

AGENT = {"User-Agent": "housing-dashboard"}
NATURE_SERVER = "https://arealeditering-dist-geo.miljoeportal.dk/geoserver/dai/ows"
AIR_SERVER = "https://arld-extgeo.miljoeportal.dk/geoserver/ows"
WATER_SERVER = "https://pulsgeo.miljoeportal.dk/geoserver/wfs"
FLOOD = "ftp://ftp.sdfe.dk/planlov/2026/{folder}/hav_farekort.gpkg"
PM25_LAYER = "luft:ID7_Luft_Koncentration_2024_PM2_5"
OWNED = {"natura", "preserved", "sea_flood", "pm25", "bathing"}  # the measures this script writes
SOURCE = ROOT / "data/reference/environment_source.json"
# Our name -> the flood server's folder, where spelling it out is not enough.
FOLDERS = {"Copenhagen": "koebenhavn"}
AROUND = (440_000, 6_030_000, 900_000, 6_410_000)  # all of Denmark, in metres
RATINGS = {
    "Udmærket badevandskvalitet": "Excellent",
    "God badevandskvalitet": "Good",
    "Tilfredsstillende badevandskvalitet": "Sufficient",
    "Ringe badevandskvalitet": "Poor",
}
SMALLEST = 10_000  # m²: shapes smaller than this cannot be seen on the map


def fetch(url: str, path: Path) -> Path:
    if not path.exists():
        for attempt in (1, 2, 3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT),
                                            timeout=300) as answer:
                    body = answer.read()
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(20 * attempt)
        path.write_bytes(body)
        print(f"  fetched {path.name}: {len(body) / 1e6:.1f} MB")
    return path


def layer(work: Path, server: str, name: str, **extra) -> gpd.GeoDataFrame:
    """Every feature of one WFS layer, fetched a page at a time."""
    pages, start, size = [], 0, 5000
    while True:
        query = urllib.parse.urlencode({
            "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": name,
            "outputFormat": "application/json", "count": size, "startIndex": start,
            "srsName": METRIC, **extra,
        })
        path = fetch(f"{server}?{query}", work / f"{name.split(':')[1]}_{start}.json")
        found = json.loads(path.read_text(encoding="utf-8"))["features"]
        if found:
            pages.append(gpd.GeoDataFrame.from_features(found, crs=METRIC))
        if len(found) < size:
            break
        start += size
    if not pages:
        raise SystemExit(f"{name}: no features")
    return pd.concat(pages, ignore_index=True)


def folder(name: str) -> str:
    if name in FOLDERS:
        return FOLDERS[name]
    plain = name.lower()
    for letter, spelled in (("æ", "ae"), ("ø", "oe"), ("å", "aa"), ("-", "_"), (" ", "_")):
        plain = plain.replace(letter, spelled)
    return plain


def flood(work: Path, name: str):
    """The municipality's draft sea-flood zone, or None when the state publishes none."""
    path = work / f"flood_{folder(name)}.gpkg"
    missing = work / f"flood_{folder(name)}.none"
    if missing.exists():
        return None
    if not path.exists():
        url = FLOOD.format(folder=folder(name))
        done = subprocess.run(
            ["curl", "-s", "--retry", "3", "--retry-all-errors", "-m", "300",
             "--user", "anonymous:", "-o", str(path), url])
        if done.returncode == 78:  # the server says there is no such file
            missing.touch()
            path.unlink(missing_ok=True)
            return None
        if done.returncode:
            path.unlink(missing_ok=True)
            raise SystemExit(f"could not fetch {url} (curl {done.returncode})")
    shapes = gpd.read_file(path).to_crs(METRIC)
    return unary_union(shapes.geometry.make_valid())


def clip(shapes: gpd.GeoDataFrame, area):
    near = shapes.iloc[shapes.sindex.query(area, predicate="intersects")]
    return unary_union(near.geometry).intersection(area)


def drawable(geometry, tolerance: int = 90):
    """The shape as GeoJSON the map can draw: simplified, without specks, in degrees."""
    if geometry is None or geometry.is_empty:
        return None
    parts = [g for g in getattr(geometry, "geoms", [geometry])
             if g.geom_type == "Polygon" and g.area >= SMALLEST]
    parts = [p.simplify(tolerance) for p in parts]
    parts = [p for p in parts if not p.is_empty and p.geom_type == "Polygon"]
    if not parts:
        return None
    degrees = gpd.GeoSeries(parts, crs=METRIC).to_crs(4326)
    shapes = [json.loads(json.dumps(mapping(p))) for p in degrees]
    coordinates = [rounded(wound(s)) for s in shapes]
    return {"type": "MultiPolygon", "coordinates": coordinates}


def checked_outlines(work: Path, towns: pd.DataFrame) -> gpd.GeoDataFrame:
    """The municipalities' outlines in metres, valid, held against Statistics Denmark's areas."""
    outlines = boundaries(work)
    outlines.index.name = "code"
    outlines["geometry"] = outlines.geometry.make_valid()

    # Hold the outlines against Statistics Denmark's official areas before using them.
    official = fetch(
        "https://api.statbank.dk/v1/data/AREALDK2/CSV?lang=en&valuePresentation=Code"
        "&ARE1=TOT&OMR%C3%85DE=*&ENHED=8120&Tid=(1)", work / "official_areas.csv")
    official = pd.read_csv(io.StringIO(official.read_text(encoding="utf-8-sig")), sep=";",
                           dtype={"OMRÅDE": str}).set_index("OMRÅDE").INDHOLD
    # The official figure leaves large lakes out and an outline takes them in (Skanderborg is
    # 9% larger), so an outline may be larger, but a smaller one has lost a piece.
    off_by = outlines.area / 1e6 / official.reindex(outlines.index) - 1
    print(f"outline areas against official: median {off_by.abs().median():.1%} off, from "
          f"{off_by.min():+.1%} ({towns.area_name[off_by.idxmin()]}) to "
          f"{off_by.max():+.1%} ({towns.area_name[off_by.idxmax()]})")
    if off_by.isna().any() or off_by.abs().median() > 0.01 or off_by.min() < -0.01 or off_by.max() > 0.10:
        raise SystemExit("the outlines do not match the official areas well enough")
    return outlines


def main(work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    towns = pd.read_csv(ROOT / "data/gold/dim_municipality.csv", dtype=str)
    towns = towns[towns.level == "municipality"].set_index("area_code")
    outlines = checked_outlines(work, towns)

    print("Natura 2000, conservation orders")
    natura = pd.concat([layer(work, NATURE_SERVER, "dai:habitat_omr"),
                        layer(work, NATURE_SERVER, "dai:fugle_bes_omr")], ignore_index=True)
    natura["geometry"] = natura.geometry.make_valid()
    preserved = layer(work, NATURE_SERVER, "dai:fredede_omr")
    # Church orders protect the view of a church, not nature.
    preserved = preserved[preserved.Fred_tnavn != "Kirkefredning"].copy()
    preserved["geometry"] = preserved.geometry.make_valid()

    print("fine particles")
    air = layer(work, AIR_SERVER, PM25_LAYER,
                bbox=",".join(map(str, AROUND)) + "," + METRIC)
    air["pm25"] = pd.to_numeric(air.PM2_5)
    centres = gpd.GeoDataFrame(air[["pm25"]], geometry=air.geometry.centroid, crs=METRIC)

    print("bathing water")
    water = layer(work, WATER_SERVER, "puls:Badevand")
    water = water[water.Closed.isna() | water.Closed.isin(["None", "False", ""])]
    water = water[water.intersects(box(*AROUND))].copy()
    water["rating"] = water.LatestClassification.map(RATINGS).fillna("Not yet rated")
    # A bathing spot sits in the water, just outside the outline: give it to the nearest.
    water = gpd.sjoin_nearest(
        water[["Name", "rating", "geometry"]], outlines[["geometry"]].reset_index(),
        max_distance=1000)
    water = water[~water.index.duplicated()]

    print("sea flood zones")
    rows, parts = [], {}
    for code, outline in outlines.geometry.items():
        name = towns.area_name[code]
        zone = flood(work, name)
        inside = {
            "natura": clip(natura, outline),
            "preserved": clip(preserved, outline),
            "sea_flood": None if zone is None else zone.intersection(outline),
        }
        cells = centres.iloc[centres.sindex.query(outline, predicate="intersects")]
        spots = water[water.code == code]
        parts[code] = {
            "land": outline.area,
            **{k: None if g is None else g.area for k, g in inside.items()},
            "pm25_sum": cells.pm25.sum(), "pm25_cells": len(cells),
            "bathing": int((spots.rating == "Excellent").sum()),
        }
        features = [
            {"type": "Feature", "properties": {"layer": key}, "geometry": shape}
            for key, geometry in inside.items()
            if (shape := drawable(geometry))
        ]
        degrees = spots.to_crs(4326)
        features += [
            {"type": "Feature", "properties": {"layer": "bathing", "name": n, "rating": r},
             "geometry": {"type": "Point", "coordinates": [round(p.x, 4), round(p.y, 4)]}}
            for n, r, p in zip(degrees.Name, degrees.rating, degrees.geometry)
        ]
        target = ROOT / "data/geo/nature" / f"{code}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"type": "FeatureCollection", "features": features},
                                     ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
    parts = pd.DataFrame(parts).T

    # Each municipality, then each wider area made wholly of municipalities we have.
    dim = pd.read_csv(ROOT / "data/gold/dim_area.csv", dtype=str)
    groups = environment.area_groups(dim, dict(zip(towns.area_name, towns.index)), parts.index)
    for code, members in groups.items():
        part = parts.loc[members]
        land = part.land.sum()
        for key in ("natura", "preserved", "sea_flood"):
            have = part[key].notna()
            if have.all():
                rows.append((code, key, part[key].sum() / land * 100))
        if part.pm25_cells.sum():
            rows.append((code, "pm25", part.pm25_sum.sum() / part.pm25_cells.sum()))
        rows.append((code, "bathing", part.bathing.sum()))
    # The vintage of a layer is read from its name or address; a register that is always the current
    # one carries the year it was downloaded. Nothing here is typed, so the file and its source agree.
    built = dt.date.today()
    periods = {"natura": str(built.year), "preserved": str(built.year), "bathing": str(built.year),
               "sea_flood": "draft " + environment.year_in(FLOOD), "pm25": environment.year_in(PM25_LAYER)}
    table = pd.DataFrame(rows, columns=["area_code", "indicator", "value"])
    table["period"] = table.indicator.map(periods)
    table["value"] = table.value.astype(float).round(3)
    path = ROOT / "data/reference/environment.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Only this script's measures are replaced: the ones build_sdg_inputs.py adds stay as they were.
    held = pd.read_csv(path, dtype={"area_code": str, "period": str}) if path.exists() else table.iloc[:0]
    environment.merge(held, table, OWNED).to_csv(path, index=False, lineterminator="\n")
    publisher, register = "Danmarks Miljøportal", "the register as downloaded: the year of the build"
    environment.write_source(SOURCE, {key: {
        "built": built.isoformat(), "vintage": periods[key], "script": "scripts/build_environment.py", **more}
        for key, more in {
            "natura": dict(publisher=publisher, licence="CC0", basis=register,
                           source="dai:habitat_omr and dai:fugle_bes_omr (arealeditering-dist-geo.miljoeportal.dk)"),
            "preserved": dict(publisher=publisher, licence="CC0", basis=register,
                              source="dai:fredede_omr (arealeditering-dist-geo.miljoeportal.dk), church orders left out"),
            "bathing": dict(publisher=publisher, licence="CC0", basis=register,
                            source="puls:Badevand (pulsgeo.miljoeportal.dk)"),
            "sea_flood": dict(publisher="Klimadatastyrelsen, the state's draft planning maps", licence="CC BY 4.0",
                              basis="the year in the address", source=FLOOD),
            "pm25": dict(publisher=f"Aarhus University (DCE), through {publisher}", licence="CC BY 4.0",
                         basis="the year in the layer's name", source=f"{PM25_LAYER} (arld-extgeo.miljoeportal.dk)"),
        }.items()})

    sizes = [p.stat().st_size for p in (ROOT / "data/geo/nature").glob("*.json")]
    print(f"{len(table)} figures; {len(sizes)} map files, {sum(sizes) / 1e6:.1f} MB in all, "
          f"largest {max(sizes) / 1e3:.0f} KB")
    for key, part in table[table.area_code.isin(parts.index)].groupby("indicator"):
        top, low = part.loc[part.value.idxmax()], part.loc[part.value.idxmin()]
        print(f"  {key:10} {len(part)} municipalities, {low.value:7.2f} "
              f"({towns.area_name[low.area_code]}) to {top.value:7.2f} ({towns.area_name[top.area_code]})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("give a folder to keep the downloads in")
    main(Path(sys.argv[1]))
