"""Download the figures from Statistics Denmark and rewrite the committed data.

Run by hand after a quarterly release: ``uv run python fetch_data.py``.
Everything is downloaded and checked before any file is written.
"""

import http.cookiejar
import json
import re
import urllib.parse
import urllib.request

import pandas as pd

import housing
import market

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


FD = "https://rkr.statbank.dk/statbank5a"
# Table -> (sub-selection code, third variable as (name, set, chosen value) or None)
FD_TABLES = {
    "BM010": ("010", ("PRIS20", "VM20PRIS010", "REAL")),
    "BM020": ("020", ("BEV20", "VM20BOL020", "SALG")),
    "BM030": ("030", None),
}


def _finans_danmark(opener, table: str, category: str, areas: list[str]) -> str:
    """One table for one property category, all quarters, as a PC-Axis file."""
    number, third = FD_TABLES[table]
    start = f"{FD}/SelectVarVal/Define.asp?MainTable={table}&PLanguage=1&PXSId=0&wsid=cftree"
    page = opener.open(start, timeout=120).read().decode("latin-1")
    times = re.findall(r'<option[^>]*value="?(\d{4}K\d)', page, re.I)
    variables = [("OMR20", f"VM20NYKOM{number}", areas), ("EJKAT20", f"VM20EJKAT{number}", [category])]
    if third:
        variables.append((third[0], third[1], [third[2]]))
    variables.append(("Tid", "", times))
    form = [
        ("TS", "ShowTable"), ("action", "urval"), ("MainTable", table), ("SubTable", "S0"),
        ("SelCont", "Indhold"), ("Contents", "Indhold"), ("PLanguage", "1"), ("FF", "20"),
        ("OldTab", "SELECT"), ("SavePXSId", "0"), ("SubjectCode", "201"), ("form", "-1"),
        ("antvar", str(len(variables))), ("tidrubr", f"rubrik{len(variables)}"),
        (f"rubrik{len(variables)}", "quarter"), ("tfrequency", "4"), ("guest", "-1"),
        ("GuestFileSize", "20000"), ("MaxFileSize", "20000"),
    ]
    for position, (name, subset, values) in enumerate(variables, start=1):
        form += [(f"V{position}", name), (f"VS{position}", subset)]
        form += [(f"var{position}", value) for value in values]
    body = urllib.parse.urlencode(form).encode()
    shown = opener.open(f"{FD}/SelectVarVal/saveselections.asp", body, timeout=180)
    file = re.search(r"queryfile=(\w+)", shown.read().decode("latin-1"))
    if not file:
        raise SystemExit(f"{table}: no file was offered; nothing was written.")
    text = opener.open(f"{FD}/temp/{file.group(1)}.px", timeout=120).read().decode("cp1252")
    # The download time would make every rebuild differ.
    return re.sub(r'CREATION-DATE="[^"]*";\r?\n', "", text).replace("\r\n", "\n")


def _market(nuts: str) -> tuple[dict[str, str], pd.DataFrame, pd.DataFrame]:
    """Download Finans Danmark's tables for Sjælland and the Capital Region."""
    members = housing.municipalities(nuts)
    codes = pd.read_csv(pd.io.common.StringIO(nuts.lstrip("\ufeff")), sep=";", dtype={"CODE": str})
    inside = set(members["084"]) | set(members["085"])
    towns = codes[(codes.LEVEL == 3) & codes.TITLE.isin(inside) & (codes.CODE != "411")]
    areas = ["00" if c == "000" else c for c in housing.AREAS] + towns.CODE.tolist()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    files = {
        f"{table.lower()}_{category}.px": _finans_danmark(opener, table, category, areas)
        for table in FD_TABLES
        for category in market.PROPERTY_CODES
    }
    of = lambda table: [t for name, t in files.items() if name.startswith(table)]
    fact = market.shape(of("bm010"), of("bm020"), of("bm030"))
    dim = market.dim_areas(files["bm010_1.px"], nuts)
    if len(dim) != len(areas) or set(fact.area_code) != set(dim.area_code):
        raise SystemExit("Finans Danmark's areas are incomplete; nothing was written.")
    return files, fact, dim


def main() -> None:
    ej56 = _table("EJ56", {"TAL": ["100", "310"]})
    # Key figures 2 and 3: sales in the price calculation and average price.
    # Type of transfer 1: ordinary free trade.
    ejen77 = _table("EJEN77", {"BNØGLE": ["2", "3"], "OVERDRAG": ["1"]})
    nuts = _get(NUTS_URL)
    updated = {t: _updated(t) for t in ("EJ56", "EJEN77")}

    fact = housing.shape(ej56, ejen77)
    files, prices, towns = _market(nuts)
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
    if housing.GOLD.joinpath("fact_square_metre_prices.csv").exists():
        before = market.load()[0].price_per_m2.count()
        if prices.price_per_m2.count() < 0.99 * before:
            raise SystemExit("Far fewer square metre prices than held; nothing was written.")

    for name, text in (("ej56.csv", ej56), ("ejen77.csv", ejen77), ("nuts_v1_2007_dk.csv", nuts)):
        (housing.BRONZE / name).write_text(text, encoding="utf-8", newline="")
    for name, text in files.items():
        (housing.BRONZE / name).write_text(text, encoding="utf-8", newline="")
    prices.to_csv(
        housing.GOLD / "fact_square_metre_prices.csv", index=False, lineterminator="\n"
    )
    towns.to_csv(housing.GOLD / "dim_municipality.csv", index=False, lineterminator="\n")
    fact.to_csv(housing.GOLD / "fact_housing_prices.csv", index=False, lineterminator="\n")
    areas.to_csv(housing.GOLD / "dim_area.csv", index=False, lineterminator="\n")
    (housing.GOLD / "sources.json").write_text(
        json.dumps(
            {
                "table_updated": updated,
                "finans_danmark_released": market.released(files["bm010_1.px"]),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    last = fact.iloc[(fact.year * 4 + fact.quarter).idxmax()]
    print(f"{len(fact)} rows written; latest quarter {last.year} Q{last.quarter}.")


if __name__ == "__main__":
    main()
