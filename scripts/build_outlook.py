"""Write data/reference/climate_outlook.csv from DMI's Climate Atlas.

Run by hand when DMI publishes a new version (about once a year), with the spreadsheet
"DMI_Klimaatlas_<version>_All-indicators.xlsx" (keep the file name: the version is read from it) from its Zenodo record
(https://doi.org/10.5281/zenodo.17491764 for v2025a):

    uv run --no-project --with openpyxl python -I scripts/build_outlook.py SPREADSHEET

DMI asks to be named as the source, with the version.
"""

import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

import openpyxl

REPO = Path(__file__).resolve().parent.parent
NUTS = REPO / "data" / "bronze" / "nuts_v1_2007_dk.csv"
OUT = REPO / "data" / "reference" / "climate_outlook.csv"

# DMI's indicator number -> our name for it
MEASURES = {"001": "temperature", "101": "rain", "107": "cloudbursts", "008": "heatwave_days",
            "010": "frost_days"}
SCENARIOS = {"Reference": "reference", "Low (RCP2.6)": "low", "Medium (RCP4.5)": "medium",
             "Very-high (RCP8.5)": "high"}
# Where the Atlas names an area differently from Statistics Denmark. It lists all
# Denmark among the municipalities.
OTHER_NAMES = {"Denmark": "000", "Vesthimmerland": "820"}
COLUMNS = ["area_code", "measure", "scenario", "period", "value", "value_low", "value_high",
           "change", "change_low", "change_high", "change_unit", "version"]
SOURCE = REPO / "data" / "reference" / "outlook_source.json"


def municipality_codes() -> dict[str, str]:
    """Danish municipality name -> code, from Statistics Denmark's classification."""
    with NUTS.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file, delimiter=";")
        return {r["TITLE"].strip(): r["CODE"].strip() for r in rows if r["LEVEL"] == "3"}


def number(cell) -> str:
    """A figure to two decimals; blank stays blank."""
    if cell is None or str(cell).strip() == "":
        return ""
    return f"{float(cell):.2f}"


def version_of(spreadsheet: str) -> str:
    """The Atlas version in the file name, e.g. v2025a; the table carries it row by row."""
    found = re.search(r"Klimaatlas_(v\d{4}[a-z])_", Path(spreadsheet).name)
    if not found:
        raise SystemExit("the version (such as v2025a) is not in the spreadsheet's file name")
    return found.group(1)


def main(spreadsheet: str) -> None:
    version = version_of(spreadsheet)
    codes = municipality_codes() | OTHER_NAMES
    sheet = openpyxl.load_workbook(spreadsheet, read_only=True, data_only=True)["Data"]
    rows = sheet.iter_rows(values_only=True)
    for row in rows:  # the table starts below some instructions
        if row and row[0] == "Area type":
            header = list(row)
            break
    else:
        raise SystemExit("the table's header row was not found")
    at = {name: i for i, name in enumerate(header)}
    found, unknown = [], set()
    for row in rows:
        if row[at["Area type"]] != "Municipality" or row[at["Season"]] != "All year":
            continue
        measure = MEASURES.get(str(row[at["Indicator ID and name"]])[:3])
        if not measure:
            continue
        name = str(row[at["Area name"]]).strip()
        if name not in codes:
            unknown.add(name)
            continue
        found.append([
            codes[name], measure, SCENARIOS[row[at["Emissions scenario"]]], row[at["Time period"]],
            number(row[at["Median"]]), number(row[at["10th pct."]]), number(row[at["90th pct."]]),
            number(row[at["Median (change)"]]), number(row[at["10th pct (change)"]]),
            number(row[at["90th pct. (change)"]]), row[at["Units (change)"]],
            version,
        ])
    if unknown:
        raise SystemExit("names not in the classification: " + ", ".join(sorted(unknown)))
    areas = {r[0] for r in found}
    if len({tuple(r[:4]) for r in found}) != len(found):
        raise SystemExit("a key (area, measure, scenario, period) appears twice")
    for measure in MEASURES.values():
        if not any(r[4] for r in found if r[1] == measure):
            raise SystemExit(f"{measure} has no figure in any row")
    # A reference period, and three scenarios in three periods, for every measure.
    expected = len(areas) * len(MEASURES) * 10
    if len(areas) != 99 or len(found) != expected:  # 98 municipalities and Denmark
        raise SystemExit(f"{len(areas)} municipalities and {len(found)} rows, expected {expected}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows(sorted(found))
    SOURCE.write_text(json.dumps({
        "source": "DMI Klimaatlas, All-indicators spreadsheet", "version": version,
        "retrieved": dt.date.today().isoformat(), "doi": "https://doi.org/10.5281/zenodo.17491764",
    }, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(found)} rows, {len(areas)} municipalities)")


if __name__ == "__main__":
    main(sys.argv[1])
