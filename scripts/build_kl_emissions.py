"""Write the municipalities' greenhouse gas totals from a saved copy of Klimaregnskabet's API answers.

    uv run python scripts/build_kl_emissions.py FOLDER && uv run python pipeline.py --offline

``FOLDER`` holds ``key_figures_<year>.jsonl.gz``, one line per municipality, each with the API's answer
for key figures as received. The API needs a personal key, so fetching is not done here and no key is
kept in this repository. Writes ``data/reference/klimaregnskabet.csv`` (municipality, year, tonnes CO2e)
and ``klimaregnskabet_source.json``. It stops, writing nothing, unless every municipality has every year.
"""

import csv
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import emissions  # noqa: E402

# The municipality's total, with agriculture and land use, in tonnes.
TOTAL = {"sektor": "Samlet", "type": "Samlet CO2-udledning", "enhed": "Ton CO2e"}
RECORD = ("https://datavejviser-indtastning.digst.govcloud.dk/dataset/"
          "klimaregnskabet-energi-og-co2-regnskabet")


def total(body: str, code: str, year: int) -> float:
    """The one figure for the municipality's total; none or two of them is a broken answer."""
    found = [x["værdi"] for x in json.loads(body)["data"] if all(x[k] == v for k, v in TOTAL.items())]
    if len(found) != 1 or found[0] is None:
        raise SystemExit(f"{code} {year}: {len(found)} totals in the answer, not one")
    return round(found[0], 1)


def main(folder: Path) -> None:
    dim = pd.read_csv(ROOT / "data/gold/dim_municipality.csv", dtype={"area_code": str})
    towns = set(dim.area_code[dim.level == "municipality"])
    rows, fetched = [], set()
    for year in emissions.KL.years:
        with gzip.open(folder / f"key_figures_{year}.jsonl.gz", "rt", encoding="utf-8") as file:
            for line in file:
                record = json.loads(line)
                code = str(int(record["municipality"]))
                if code in towns and int(record["year"]) == year:
                    rows.append((code, year, emissions.ALL, total(record["body"], code, year)))
                    fetched.add(record["fetched"])
    have = [(code, year) for code, year, _, _ in rows]
    missing = {(t, y) for t in towns for y in emissions.KL.years} - set(have)
    if missing or len(have) != len(set(have)):
        raise SystemExit(f"{len(missing)} municipality-years missing, {len(have) - len(set(have))} twice")
    out = ROOT / "data/reference"
    with open(out / f"{emissions.KL.name}.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["area_code", "year", "sector", "tonnes"])
        writer.writerows(sorted(rows))
    source = {"publisher": "KL, Klimaregnskabet", "url": "https://klimaregnskabet.dk", "record": RECORD,
              "licence": "CC BY 4.0", "retrieved": max(fetched), "method_note": "v5.1"}
    (out / f"{emissions.KL.name}_source.json").write_text(json.dumps(source, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows):,} rows, {len(towns)} municipalities, retrieved {max(fetched)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
