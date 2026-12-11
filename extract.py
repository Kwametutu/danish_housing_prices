"""Everything that talks to the two publishers. Nothing here writes a file."""

import http.client
import http.cookiejar
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

import context
import housing
import market

TIMEOUT = 120
WAITS = (5, 30, 90)  # seconds before each retry

API = "https://api.statbank.dk/v1"
NUTS_URL = "https://www.dst.dk/klassifikationsbilag/5d18d1e0-400b-4505-92ad-6782915980a3csv_en"
FD = "https://rkr.statbank.dk/statbank5a"
# Table -> (sub-selection code, third variable as (name, set, chosen value) or None)
FD_TABLES = {
    "BM010": ("010", ("PRIS20", "VM20PRIS010", "REAL")),
    "BM020": ("020", ("BEV20", "VM20BOL020", "SALG")),
    "BM030": ("030", None),
}


def transient(error: Exception) -> bool:
    """Worth trying again: a dropped line, a timeout, "too many requests" or a server fault."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code == 429 or error.code >= 500
    return isinstance(
        error, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)
    )


def with_retries(call, sleep=time.sleep):
    """``call()``, retried after a growing wait while the failure is transient."""
    for wait in WAITS:
        try:
            return call()
        except Exception as error:
            if not transient(error):
                raise
            sleep(wait)
    return call()


def _get(url: str, body: dict | None = None) -> str:
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )

    def call():
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            return answer.read().decode("utf-8-sig")

    return with_retries(call)


# The two price tables: file -> (table, what is chosen besides area, type and time).
# EJEN77's key figures 2 and 3: sales in the price calculation and average price;
# type of transfer 1: ordinary free trade.
PRICE_QUERIES = {
    "ej56.csv": ("EJ56", {"TAL": ["100", "310"]}),
    "ejen77.csv": ("EJEN77", {"BNØGLE": ["2", "3"], "OVERDRAG": ["1"]}),
}
NUTS_FILE = "nuts_v1_2007_dk.csv"
FINANS_DANMARK = "finans_danmark"


def _price_selection(extra: dict[str, list[str]]) -> dict[str, list[str]]:
    return {
        "OMRÅDE": list(housing.AREAS),
        "EJENDOMSKATE": list(housing.PROPERTY_TYPES),
        **extra,
        "Tid": ["*"],
    }


def _px_files() -> dict[str, tuple[str, str]]:
    return {f"{table.lower()}_{category}.px": (table, category)
            for table in FD_TABLES for category in market.PROPERTY_CODES}


def requests() -> dict[str, tuple[str | None, str]]:
    """Every file kept in bronze: whose release it follows, and the question it answers.

    A file is fetched again when that release moves or the question changes. To add a
    Statistics Denmark table, add it to ``context.QUERIES``; nothing here changes.
    """
    found = {NUTS_FILE: (None, NUTS_URL)}
    for name, (table, extra) in PRICE_QUERIES.items():
        question = [table, "BULK", "en", _price_selection(extra)]
        found[name] = (table, json.dumps(question, ensure_ascii=False))
    for name, (table, selection) in context.QUERIES.items():
        found[name] = (table, json.dumps([table, "CSV", "en", selection], ensure_ascii=False))
    for name, (table, category) in _px_files().items():
        covered = [sorted(housing.AREAS), sorted(housing.PROVINCES)]
        question = [table, FD_TABLES[table], category, *covered]
        found[name] = (FINANS_DANMARK, json.dumps(question))
    return found


def _table(table: str, extra: dict[str, list[str]]) -> str:
    chosen = _price_selection(extra)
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


def _context(table: str, selection: dict[str, list[str]]) -> str:
    # "CSV", not "BULK": the compact format leaves out cells that are zero, and a missing
    # row would then read as "not known".
    return _get(
        f"{API}/data",
        {
            "table": table,
            "format": "CSV",
            "lang": "en",
            "valuePresentation": "Code",
            "variables": [{"code": k, "values": v} for k, v in selection.items()],
        },
    )


def _updated(table: str) -> str:
    return json.loads(_get(f"{API}/tableinfo/{table}?lang=en&format=JSON"))["updated"]


def _px_once(table: str, category: str, areas: list[str]) -> str:
    """One Finans Danmark table for one property category, all quarters, as PC-Axis."""
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    number, third = FD_TABLES[table]
    start = f"{FD}/SelectVarVal/Define.asp?MainTable={table}&PLanguage=1&PXSId=0&wsid=cftree"
    page = opener.open(start, timeout=TIMEOUT).read().decode("latin-1")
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
    shown = opener.open(f"{FD}/SelectVarVal/saveselections.asp", body, timeout=TIMEOUT)
    file = re.search(r"queryfile=(\w+)", shown.read().decode("latin-1"))
    if not file:
        raise RuntimeError(f"{table}: Finans Danmark offered no file")
    text = opener.open(f"{FD}/temp/{file.group(1)}.px", timeout=TIMEOUT).read().decode("cp1252")
    # The download time would make every rebuild differ.
    return re.sub(r'CREATION-DATE="[^"]*";\r?\n', "", text).replace("\r\n", "\n")


def _px(table: str, category: str, areas: list[str]) -> str:
    return with_retries(lambda: _px_once(table, category, areas))


def market_areas(nuts: str) -> list[str]:
    """Finans Danmark's codes for the country, the areas and each municipality shown."""
    members = housing.municipalities(nuts)
    codes = pd.read_csv(io.StringIO(nuts.lstrip("﻿")), sep=";", dtype={"CODE": str})
    inside = {town for province in housing.PROVINCES for town in members[province]}
    towns = codes[(codes.LEVEL == 3) & codes.TITLE.isin(inside) & (codes.CODE != "411")]
    return ["00" if c == "000" else c for c in housing.AREAS] + towns.CODE.tolist()


class Publishers:
    """Statistics Denmark and Finans Danmark."""

    def releases(self) -> dict:
        """When each table was last updated: a few small requests, no full download."""
        updated = {table: _updated(table) for table in ("EJ56", "EJEN77", *context.TABLES)}
        prices = {table: market.released(_px(table, "1", ["00"])) for table in FD_TABLES}
        return {
            "table_updated": updated,
            "finans_danmark_released": max(prices.values()),
            "finans_danmark_tables": prices,
        }

    def download(self, names) -> dict[str, str]:
        """The named files as received."""
        names = set(names)
        nuts = _get(NUTS_URL)  # always needed: it says which municipalities to ask for
        files = {NUTS_FILE: nuts} if NUTS_FILE in names else {}
        for name, (table, extra) in PRICE_QUERIES.items():
            if name in names:
                files[name] = _table(table, extra)
        for name, (table, selection) in context.QUERIES.items():
            if name in names:
                files[name] = _context(table, selection)
        areas = market_areas(nuts)
        for name, (table, category) in _px_files().items():
            if name in names:
                files[name] = _px(table, category, areas)
        return files
