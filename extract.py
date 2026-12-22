"""Everything that talks to the publishers. Nothing here writes a file."""

import datetime as dt
import http.client
import http.cookiejar
import io
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import certifi
import pandas as pd

import context
import housing
import market
import parishes
import places
import postcodes
import weather

TIMEOUT = 120
WAITS = (5, 30, 90)  # seconds before each retry

API = "https://api.statbank.dk/v1"
NUTS_URL = "https://www.dst.dk/klassifikationsbilag/5d18d1e0-400b-4505-92ad-6782915980a3csv_en"
FD = "https://rkr.statbank.dk/statbank5a"
DMI = "https://opendataapi.dmi.dk/v2/climateData/collections"
DMI_LIMIT = 50_000
ENERGINET = "https://api.energidataservice.dk/dataset/CapacityPerMunicipality"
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


def trusted() -> ssl.SSLContext:
    """The computer's certificates and certifi's too.

    Energinet's certificate rests on a newer authority that the Python uv installs does
    not find on a Mac. Checking stays on.
    """
    found = ssl.create_default_context()
    found.load_verify_locations(certifi.where())
    return found


def _get(url: str, body: dict | None = None) -> str:
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )

    def call():
        with urllib.request.urlopen(request, timeout=TIMEOUT, context=trusted()) as answer:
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
            for table in (*FD_TABLES, *postcodes.TABLES) for category in market.PROPERTY_CODES}


def last_full_year(today: dt.date | None = None) -> int:
    """The newest year DMI has finished checking: last year's figures are ready by March."""
    today = today or dt.date.today()
    return today.year - (1 if today.month >= 3 else 2)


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
        if table in FD_TABLES:
            covered = [sorted(housing.AREAS), sorted(housing.PROVINCES)]
            question = [table, FD_TABLES[table], category, *covered]
        else:
            question = [table, postcodes.TABLES[table], category, postcodes.WANTED,
                        postcodes.QUARTERS]
        found[name] = (FINANS_DANMARK, json.dumps(question))
    table, selection = postcodes.RESIDENTS_QUERY
    found[postcodes.RESIDENTS_FILE] = (table, json.dumps([table, "CSV", "en", selection]))
    for name, (table, selection) in parishes.QUERIES.items():
        found[name] = (table, json.dumps([table, "CSV", "en", selection], ensure_ascii=False))
    for name, table in places.TABLES.items():
        # Only the list of values, which says which postcode, parish or town lies in which municipality.
        found[name] = (table, json.dumps([table, "VALUES"]))
    # A new full year changes the question, so it is then fetched.
    found[weather.WEATHER_FILE] = ("DMI", json.dumps(
        [DMI, list(weather.PARAMETERS), weather_span()]))
    found[weather.POWER_FILE] = ("ENERGINET", json.dumps([ENERGINET, list(weather.POWER_COLUMNS)]))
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
    if selection.get("Tid") == [context.EVERY_K4]:
        # The fourth quarter of each year, to the newest the table holds: no year to bump by hand.
        info = json.loads(_get(f"{API}/tableinfo/{table}?lang=en&format=JSON"))
        periods = [v["id"] for x in info["variables"] if x["id"] == "Tid" for v in x["values"]]
        selection = {**selection, "Tid": [p for p in periods if p.endswith("K4")
                                          and int(p[:4]) >= context.HISTORY_FIRST]}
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


def _px_once(table: str, category: str, areas: list[str] | None) -> str:
    """One Finans Danmark table for one property category, as PC-Axis.

    The area tables are asked for all quarters. The postcode tables are asked for the
    latest ones only, and ``areas`` may be None for every postcode we cover.
    """
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    start = f"{FD}/SelectVarVal/Define.asp?MainTable={table}&PLanguage=1&PXSId=0&wsid=cftree"
    page = opener.open(start, timeout=TIMEOUT).read().decode("latin-1")
    times = re.findall(r'<option[^>]*value="?(\d{4}K\d)', page, re.I)
    if table in FD_TABLES:
        number, third = FD_TABLES[table]
        variables = [("OMR20", f"VM20NYKOM{number}", areas),
                     ("EJKAT20", f"VM20EJKAT{number}", [category])]
    else:
        places, kinds, third = postcodes.TABLES[table]
        variables = [("PNR20", places, areas or _postcode_options(page)),
                     ("EJKAT20", kinds, [category])]
        times = times[: postcodes.QUARTERS]  # the form lists the newest first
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


def _postcode_options(page: str) -> list[str]:
    """The codes of the postcodes we cover, as the form lists them."""
    choices = re.search(r'<select[^>]*name="?var1"?[^>]*>(.*?)</select>', page, re.S | re.I)
    low, high = postcodes.WANTED
    found = [c for c in re.findall(r'<option[^>]*value="?(\d{4})"?', choices.group(1), re.I)
             if low <= int(c) <= high] if choices else []
    if not found:
        raise RuntimeError("Finans Danmark's form lists no postcodes")
    return found


def _px(table: str, category: str, areas: list[str] | None) -> str:
    return with_retries(lambda: _px_once(table, category, areas))


def _semicolons(header: list[str], rows: list[tuple]) -> str:
    return "".join(";".join(str(cell) for cell in row) + "\n" for row in [header, *rows])


def weather_span() -> str:
    """The dates asked of DMI. It filters on when a year starts, in Danish time, which is
    the evening of 31 December before: so the first date sits in the year before."""
    return f"{weather.FIRST_YEAR - 1}-06-01T00:00:00Z/{last_full_year()}-06-30T00:00:00Z"


def _weather() -> str:
    """DMI's yearly figures for every municipality and for Denmark, only the fields used."""
    rows = []
    span = weather_span()
    for parameter in weather.PARAMETERS:
        for collection in ("municipalityValue", "countryValue"):
            url = (f"{DMI}/{collection}/items?parameterId={parameter}&timeResolution=year"
                   f"&limit={DMI_LIMIT}&datetime={span}")
            features = json.loads(_get(url))["features"]
            if not features or len(features) >= DMI_LIMIT:
                raise RuntimeError(f"DMI sent {len(features)} figures for {parameter}")
            for feature in features:
                found = feature["properties"]
                area = found.get("municipalityId") or weather.COUNTRY
                rows.append((area, parameter, int(found["from"][:4]), found["value"]))
    # DMI sends a figure twice now and then (Denmark's sunshine in 2021). An exact
    # repeat is dropped; two different figures for one year are refused by the check.
    return _semicolons(["municipalityId", "parameterId", "year", "value"], sorted(set(rows)))


def month_ended(month: str, today: dt.date | None = None) -> bool:
    """Whether the month that starts on ``month`` (YYYY-MM-DD) is over.

    Energinet shows the month in progress and may withdraw it: on 18 December 2026 it showed a December with
    8.254 MW of wind in Copenhagen, gone by 22 December, when November (10.654 MW) was again the latest.
    """
    return month[:7] < (today or dt.date.today()).strftime("%Y-%m")


def _power() -> str:
    """Energinet's capacity by municipality in the latest month that has ended, only the fields used."""
    records = [r for r in json.loads(_get(f"{ENERGINET}?limit=400&sort=Month%20DESC"))["records"]
               if month_ended(r["Month"][:10])]
    month = max(r["Month"][:10] for r in records)
    rows = sorted(
        (int(r["MunicipalityNo"]), *(r[column] for column in weather.POWER_COLUMNS))
        for r in records if r["Month"][:10] == month
    )
    return _semicolons(["Month", "MunicipalityNo", *weather.POWER_COLUMNS],
                       [(month, *row) for row in rows])


def power_month(text: str) -> str:
    """The first day of the month Energinet's file is for."""
    return text.split("\n")[1][:10]


def market_areas(nuts: str) -> list[str]:
    """Finans Danmark's codes for the country, the areas and each municipality shown."""
    members = housing.municipalities(nuts)
    codes = pd.read_csv(io.StringIO(nuts.lstrip("﻿")), sep=";", dtype={"CODE": str})
    inside = {town for province in housing.PROVINCES for town in members[province]}
    towns = codes[(codes.LEVEL == 3) & codes.TITLE.isin(inside) & (codes.CODE != "411")]
    return ["00" if c == "000" else c for c in housing.AREAS] + towns.CODE.tolist()


class Publishers:
    """Statistics Denmark, Finans Danmark, DMI and Energinet."""

    _power_now: str | None = None

    def releases(self) -> dict:
        """When each table was last updated: a few small requests, no full download."""
        tables = ("EJ56", "EJEN77", postcodes.RESIDENTS_QUERY[0], *places.TABLES.values(), *parishes.TABLES, *context.TABLES)
        updated = {table: _updated(table) for table in tables}
        updated["DMI"] = f"{last_full_year()}-12-31"
        try:
            # Energinet limits how often it may be asked, so the answer is kept for the
            # download. It is not worth holding back new house prices for.
            self._power_now = _power()
            updated["ENERGINET"] = power_month(self._power_now)
        except Exception as error:
            print(f"warning: Energinet did not answer ({type(error).__name__}: {error})")
            updated["ENERGINET"] = None
        prices = {}
        for table, areas in (*((t, ["00"]) for t in FD_TABLES), *((t, ["5000"]) for t in postcodes.TABLES)):
            try:
                prices[table] = market.released(_px(table, "1", areas))
            except Exception as error:
                # A table the publisher did not offer keeps its published date (the pipeline fills it in),
                # so its files are not asked for and the copy already held stays.
                print(f"warning: Finans Danmark did not offer {table} ({type(error).__name__}: {error}); "
                      f"the copy already kept is kept and the table is asked for again at the next run")
                prices[table] = None
        offered = [stamp for stamp in prices.values() if stamp]
        if not offered:
            raise RuntimeError("Finans Danmark offered no file for any table")
        return {
            "table_updated": updated,
            "finans_danmark_released": max(offered),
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
        if postcodes.RESIDENTS_FILE in names:
            files[postcodes.RESIDENTS_FILE] = _context(*postcodes.RESIDENTS_QUERY)
        for name, (table, selection) in parishes.QUERIES.items():
            if name in names:
                files[name] = _context(table, selection)
        for name, table in places.TABLES.items():
            if name in names:
                files[name] = _get(f"{API}/tableinfo/{table}?lang=en&format=JSON")
        if weather.WEATHER_FILE in names:
            files[weather.WEATHER_FILE] = _weather()
        if weather.POWER_FILE in names:
            files[weather.POWER_FILE] = self._power_now or _power()
        areas = market_areas(nuts)
        for name, (table, category) in _px_files().items():
            if name in names:
                files[name] = _px(table, category, areas if table in FD_TABLES else None)
        return files
