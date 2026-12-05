"""Download the figures from Statistics Denmark and rewrite the committed data.

Run by hand after a quarterly release: ``uv run python fetch_data.py``.
Everything is downloaded and checked before any file is written.
"""

import json
import urllib.request

import pandas as pd

import housing

API = "https://api.statbank.dk/v1"
NUTS_URL = "https://www.dst.dk/klassifikationsbilag/5d18d1e0-400b-4505-92ad-6782915980a3csv_en"


def _get(url: str, body: dict | None = None) -> str:
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as answer:
        return answer.read().decode("utf-8-sig")


def _table(table: str, extra: dict[str, list[str]]) -> str:
    chosen = {
        "OMRÅDE": list(housing.AREAS),
        "EJENDOMSKATE": list(housing.PROPERTY_TYPES),
        **extra,
        "Tid": ["*"],
    }
    return _get(
        f"{API}/data",
        {
            "table": table,
            "format": "BULK",
            "lang": "en",
            "valuePresentation": "Code",
            "variables": [{"code": k, "values": v} for k, v in chosen.items()],
        },
    )


def _updated(table: str) -> str:
    return json.loads(_get(f"{API}/tableinfo/{table}?lang=en&format=JSON"))["updated"]


def main() -> None:
    ej56 = _table("EJ56", {"TAL": ["100", "310"]})
    # Key figures 2 and 3: sales in the price calculation and average price.
    # Type of transfer 1: ordinary free trade.
    ejen77 = _table("EJEN77", {"BNØGLE": ["2", "3"], "OVERDRAG": ["1"]})
    nuts = _get(NUTS_URL)
    updated = {t: _updated(t) for t in ("EJ56", "EJEN77")}

    fact = housing.shape(ej56, ejen77)
    members = housing.municipalities(nuts)
    areas = pd.DataFrame(
        {
            "area_code": code,
            "area_name": name,
            "area_group": group,
            "municipalities": ", ".join(members.get(code, [])),
        }
        for code, (name, group) in housing.AREAS.items()
    )
    if set(fact.area_code) != set(housing.AREAS) or fact.price_index.isna().all():
        raise SystemExit("The download is incomplete; nothing was written.")
    if housing.GOLD.joinpath("fact_housing_prices.csv").exists():
        held = len(housing.load()[0])
        if len(fact) < held:
            raise SystemExit(f"{len(fact)} rows, fewer than the {held} held; nothing was written.")

    for name, text in (("ej56.csv", ej56), ("ejen77.csv", ejen77), ("nuts_v1_2007_dk.csv", nuts)):
        (housing.BRONZE / name).write_text(text, encoding="utf-8", newline="")
    fact.to_csv(housing.GOLD / "fact_housing_prices.csv", index=False, lineterminator="\n")
    areas.to_csv(housing.GOLD / "dim_area.csv", index=False, lineterminator="\n")
    (housing.GOLD / "sources.json").write_text(
        json.dumps({"table_updated": updated}, indent=2) + "\n", encoding="utf-8"
    )
    last = fact.iloc[(fact.year * 4 + fact.quarter).idxmax()]
    print(f"{len(fact)} rows written; latest quarter {last.year} Q{last.quarter}.")


if __name__ == "__main__":
    main()
