"""Fetch Statistics Denmark's municipality groups (Kommunegrupper, v1:2018-) for ``pipeline.py``.

    PYTHONPATH=. .venv/bin/python scripts/fetch_municipality_groups.py

Statistics Denmark puts each of the 98 municipalities in one of five groups by its access to jobs and the size of its
largest town: capital, metropolitan, provincial, commuter and rural municipalities
(https://www.dst.dk/da/Statistik/dokumentation/nomenklaturer/kommunegrupper). The same groups are the KOMGRP of the
waste tables. The classification changes only with a new version, so it is a reference file, fetched by hand.
Writes ``data/reference/municipality_groups.csv`` (area_code, dst_group) and ``municipality_groups_source.json``.
Licence: CC BY 4.0, Statistics Denmark named as the source.
"""

import csv
import io
import json
import urllib.request
from datetime import date
from pathlib import Path

URL = "https://www.dst.dk/klassifikationsbilag/edaa83b4-6045-4708-9493-bff4d71282d8csv_da"
OUT = Path(__file__).resolve().parent.parent / "data" / "reference"
GROUPS = {"Hovedstadskommuner": "1", "Storbykommuner": "2", "Provinsbykommuner": "3", "Oplandskommuner": "4",
          "Landkommuner": "5"}


def parse(text: str) -> list[tuple[str, str]]:
    """(area_code, group code) for every municipality; level 1 rows are the groups, level 2 their members."""
    rows, group = [], None
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"):
        if row["NIVEAU"] == "1":
            group = GROUPS[row["TITEL"]]  # a renamed or new group stops the fetch here
        elif row["NIVEAU"] == "2":
            rows.append((row["KODE"].zfill(3), group))
    codes = [code for code, _ in rows]
    if len(codes) != 98 or len(set(codes)) != 98 or {g for _, g in rows} != set(GROUPS.values()):
        raise SystemExit(f"unexpected classification: {len(codes)} rows, {len(set(codes))} municipalities")
    return sorted(rows)


def main() -> None:
    with urllib.request.urlopen(URL, timeout=60) as reply:
        rows = parse(reply.read().decode("utf-8"))
    with open(OUT / "municipality_groups.csv", "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["area_code", "dst_group"])
        writer.writerows(rows)
    (OUT / "municipality_groups_source.json").write_text(json.dumps({
        "publisher": "Statistics Denmark", "classification": "Kommunegrupper, v1:2018-", "url": URL,
        "retrieved": date.today().isoformat(), "licence": "CC BY 4.0",
        "script": "scripts/fetch_municipality_groups.py"}, indent=2) + "\n", encoding="utf-8")
    print(len(rows), "municipalities written")


if __name__ == "__main__":
    main()
