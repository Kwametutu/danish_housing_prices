"""Add the protected-nature, air-quality and nitrogen figures to ``data/reference/environment.csv``.

    uv run --with geopandas --with pyogrio python scripts/build_sdg_inputs.py WORKDIR

Adds four measures for the SDG index and the nature pages, and leaves every row already in the
file exactly as it is (``environment.merge`` refuses to touch any other measure). Downloads are
kept in WORKDIR and not fetched twice. All sources are open and need no account:

- ``protected_nature``: the registered protected nature (section 3 of the Nature Protection Act)
  of Danmarks Miljøportal, layer ``dai:bes_naturtyper`` (CC0), registrations in force only. The
  register is the municipalities' own and is guidance: the status of a parcel can change from
  year to year.
- ``no2``, ``pm10``: Aarhus University (DCE), yearly mean on 1 km squares, 2024 (CC BY 4.0).
  Computed as the existing ``pm25`` is: the mean of the squares whose centre lies in the
  municipality. The script computes ``pm25`` again by the same code and stops unless it
  reproduces the published figure.
- ``n_deposition``: DCE, total nitrogen deposition 2024 in kg N per hectare (CC BY 4.0), a layer
  of irregular zones, not squares, so the mean is weighted by the area of each zone inside the
  municipality.
"""

import datetime as dt
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import environment  # noqa: E402
from build_environment import (  # noqa: E402
    AIR_SERVER, AROUND, METRIC, NATURE_SERVER, checked_outlines, clip, layer,
)

AIR = "luft:ID{id}_Luft_Koncentration_2024_{name}"
# measure -> (layer, attribute, unit named in the layer)
GRIDS = {
    "pm25": (AIR.format(id=7, name="PM2_5"), "PM2_5", "mikrogram PM2.5/m3 (aarsmiddel)"),
    "no2": (AIR.format(id=6, name="NO2"), "NO2", "mikrogram NO2/m3 (aarsmiddel)"),
    "pm10": (AIR.format(id=8, name="PM10"), "PM10", "mikrogram PM10/m3 (aarsmiddel)"),
}
DEPOSITION = ("luft:ID14_Luft_Deposition_2024_TotN", "Tot_N", "kilogram N pr. hektar pr. aar")
PROTECTED = "dai:bes_naturtyper"
IN_FORCE = 3  # Statuskode 3, "Gældende / Vedtaget"
OWNED = {"protected_nature", "no2", "pm10", "n_deposition"}
# The year in a layer's name; a register that is always the current one carries the year of the build.
PERIODS = {"protected_nature": str(dt.date.today().year), "no2": environment.year_in(GRIDS["no2"][0]),
           "pm10": environment.year_in(GRIDS["pm10"][0]), "n_deposition": environment.year_in(DEPOSITION[0])}
SOURCE = ROOT / "data/reference/environment_source.json"
# An outline may be covered less than this by the deposition zones only if the layer has holes.
COVERED = 0.95


def grid_parts(work: Path, outlines: gpd.GeoDataFrame, key: str) -> pd.DataFrame:
    """Per municipality: the number of 1 km squares (``weight``) and the sum of their figures."""
    name, attribute, unit = GRIDS[key]
    squares = layer(work, AIR_SERVER, name, bbox=",".join(map(str, AROUND)) + "," + METRIC)
    if set(squares[f"Enhed_{attribute.replace('_', '')}"]) != {unit}:
        raise SystemExit(f"{name}: the unit is not {unit}")
    squares["figure"] = pd.to_numeric(squares[attribute])
    if squares.figure.isna().any():
        raise SystemExit(f"{name}: a square has no figure")
    centres = gpd.GeoDataFrame(squares[["figure"]], geometry=squares.geometry.centroid, crs=METRIC)
    rows = {}
    for code, outline in outlines.geometry.items():
        cells = centres.iloc[centres.sindex.query(outline, predicate="intersects")]
        rows[code] = (len(cells), cells.figure.sum()) if len(cells) else (None, None)
    return pd.DataFrame(rows, index=["weight", "total"]).T


def deposition_parts(work: Path, outlines: gpd.GeoDataFrame) -> pd.DataFrame:
    """Per municipality: the area covered by the zones (``weight``) and the sum of figure times area."""
    name, attribute, unit = DEPOSITION
    zones = layer(work, AIR_SERVER, name)
    if set(zones.Enhed) != {unit}:
        raise SystemExit(f"{name}: the unit is not {unit}")
    zones["figure"] = pd.to_numeric(zones[attribute])
    zones["geometry"] = zones.geometry.make_valid()
    rows, thin = {}, []
    for code, outline in outlines.geometry.items():
        near = zones.iloc[zones.sindex.query(outline, predicate="intersects")]
        inside = near.geometry.intersection(outline)
        area = inside.area
        covered = area.sum()
        if covered < COVERED * outline.area:
            thin.append((code, covered / outline.area))
        rows[code] = (covered, float((near.figure * area).sum())) if covered > 0 else (None, None)
    if thin:
        raise SystemExit(f"{name}: the zones cover under {COVERED:.0%} of {thin[:5]}")
    return pd.DataFrame(rows, index=["weight", "total"]).T


def protected_parts(work: Path, outlines: gpd.GeoDataFrame) -> pd.DataFrame:
    """Per municipality: its land area (``weight``) and the protected area in it (``total``)."""
    kept = layer(work, NATURE_SERVER, PROTECTED, cql_filter=f"Statuskode={IN_FORCE}",
                 propertyName="Objekt_id,Statuskode,Shape")
    if kept.Objekt_id.duplicated().any():
        raise SystemExit(f"{PROTECTED}: a registration came twice in the pages")
    if (pd.to_numeric(kept.Statuskode) != IN_FORCE).any():
        raise SystemExit(f"{PROTECTED}: a registration not in force came through the filter")
    print(f"  {len(kept):,} registrations in force")
    kept["geometry"] = kept.geometry.make_valid()
    rows = {}
    for code, outline in outlines.geometry.items():
        rows[code] = (outline.area, clip(kept, outline).area)
    return pd.DataFrame(rows, index=["weight", "total"]).T


def main(work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    towns = pd.read_csv(ROOT / "data/gold/dim_municipality.csv", dtype=str)
    towns = towns[towns.level == "municipality"].set_index("area_code")
    outlines = checked_outlines(work, towns)
    dim = pd.read_csv(ROOT / "data/gold/dim_area.csv", dtype=str)
    groups = environment.area_groups(dim, dict(zip(towns.area_name, towns.index)), outlines.index)

    path = ROOT / "data/reference/environment.csv"
    held = pd.read_csv(path, dtype={"area_code": str, "period": str})

    print("fine particles again, to prove the method matches the published figure")
    again = environment.rollup(grid_parts(work, outlines, "pm25"), groups)
    published = held[held.indicator == "pm25"].set_index("area_code").value
    off = (again.round(3).reindex(published.index) - published).abs()
    if off.isna().any() or off.max() > 0.0015:
        raise SystemExit(f"the published pm25 is not reproduced: largest difference {off.max()}")
    print(f"  pm25 reproduced for {len(published)} areas, largest difference {off.max():.4f}")

    figures = {
        "no2": environment.rollup(grid_parts(work, outlines, "no2"), groups),
        "pm10": environment.rollup(grid_parts(work, outlines, "pm10"), groups),
        "n_deposition": environment.rollup(deposition_parts(work, outlines), groups),
        "protected_nature": environment.rollup(protected_parts(work, outlines), groups, scale=100),
    }
    new = pd.concat([
        pd.DataFrame({"area_code": values.index, "indicator": key, "period": PERIODS[key],
                      "value": values.round(3).to_numpy()})
        for key, values in figures.items()
    ], ignore_index=True)
    merged = environment.merge(held, new, OWNED)
    merged.to_csv(path, index=False, lineterminator="\n")
    publisher, dce = "Danmarks Miljøportal", "Aarhus University (DCE), through Danmarks Miljøportal"
    layers = {
        key: {"built": dt.date.today().isoformat(), "vintage": PERIODS[key], "script": "scripts/build_sdg_inputs.py",
              "publisher": dce, "licence": "CC BY 4.0", "basis": "the year in the layer's name",
              "source": f"{name} (arld-extgeo.miljoeportal.dk)"}
        for key, name in (("no2", GRIDS["no2"][0]), ("pm10", GRIDS["pm10"][0]), ("n_deposition", DEPOSITION[0]))}
    layers["protected_nature"] = {
        "built": dt.date.today().isoformat(), "vintage": PERIODS["protected_nature"],
        "script": "scripts/build_sdg_inputs.py", "publisher": publisher, "licence": "CC0",
        "basis": "the register as downloaded: the year of the build",
        "source": f"{PROTECTED}, registrations in force (arealeditering-dist-geo.miljoeportal.dk)"}
    environment.write_source(SOURCE, layers)

    for key, values in figures.items():
        mine = values.reindex(towns.index)
        top, low = mine.idxmax(), mine.idxmin()
        print(f"  {key:17} {mine.notna().sum()} municipalities, {mine.min():8.2f} "
              f"({towns.area_name[low]}) to {mine.max():8.2f} ({towns.area_name[top]})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("give a folder to keep the downloads in")
    main(Path(sys.argv[1]))
