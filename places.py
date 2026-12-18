"""Places that lie in a municipality: postcodes, parishes and towns.

Many places belong to one municipality (Brønshøj, Vanløse and Nørrebro are all in Copenhagen), so a
reader who types a place finds the municipality it lies in. The three lists are the value lists
of Statistics Denmark's own tables, which say where each place lies:

* POSTNR2, residents by municipality and postcode ("101 København - 2700 Brønshøj");
* SOGN1, residents by parish ("7068 Brønshøj (København Municipality)");
* BY1, residents by locality ("101-00101": the first three digits are the municipality).

A postcode that crosses a municipal border is listed under each municipality it reaches. A parish that
crosses one ("Vejle Municipality, Hedensted") is listed under the first municipality named, which is the
one Statistics Denmark gives as its own. Shapes what ``extract.py`` downloads. No network access here.
"""

import json
import re

import pandas as pd

import postcodes as postcodes_module
from weather import Bad

TABLES = {"postnr2_values.json": "POSTNR2", "sogn1_values.json": "SOGN1", "by1_values.json": "BY1"}
FILES = list(TABLES)
DIM = "dim_place.csv"
COLUMNS = ["place", "kind", "postcode", "area_code"]
KINDS = ("postcode", "parish", "town", "parish and town")
NOT_PLACES = re.compile(r"Municipality|Region|Rural areas|Without|\(part of|Total|Ukendt|Unknown", re.IGNORECASE)


def _values(text: str, name: str) -> list[dict]:
    try:
        return json.loads(text)["variables"][0]["values"]
    except (KeyError, IndexError, ValueError, TypeError) as error:
        raise Bad(f"the list of places in {name} cannot be read: {error}") from error


def _same(name: str) -> str:
    """A municipality's name as comparable text: one publisher writes Århus, another Aarhus."""
    return name.strip().lower().replace("å", "aa")


def municipality_codes(postcodes: str) -> dict[str, str]:
    """Municipality name -> its number, from the postcode list ("101 København - 2700 Brønshøj")."""
    found = {}
    for value in _values(postcodes, "POSTNR2"):
        match = re.match(r"^(\d{3}) (.+?) - \d{4} ", value["text"])
        if match:
            found[_same(match.group(2))] = match.group(1)
    return found


def _postcodes(postcodes: str, residents: str, municipalities: set[str]) -> list[tuple]:
    """Postcodes with the municipalities that hold a real part of them (the rule of ``postcodes.areas``)."""
    people = postcodes_module.residents(residents)
    people = people[people.people > 0]
    pairs = people.groupby(["area_code", "pnr"]).people.sum().reset_index()
    pairs["of_postcode"] = pairs.people / pairs.pnr.map(pairs.groupby("pnr").people.sum())
    pairs["of_town"] = pairs.people / pairs.area_code.map(pairs.groupby("area_code").people.sum())
    real = {(row.area_code, row.pnr) for row in pairs.itertuples()
            if row.of_postcode >= postcodes_module.OF_THE_POSTCODE or row.of_town >= postcodes_module.OF_THE_TOWN}
    rows = []
    for value in _values(postcodes, "POSTNR2"):
        match = re.match(r"^(\d{3}) .+? - (\d{4}) (.+)$", value["text"])
        if (match and match.group(1) in municipalities and not NOT_PLACES.search(match.group(3))
                and (match.group(1), int(match.group(2))) in real):
            rows.append((match.group(3).strip(), "postcode", match.group(2), match.group(1)))
    return rows


def _parishes(parishes: str, codes: dict[str, str], municipalities: set[str],
              with_code: bool = False) -> list[tuple]:
    """Each parish as a place or, ``with_code``, as (parish number, name, municipality)."""
    rows = []
    for value in _values(parishes, "SOGN1"):
        match = re.match(r"^(\d{4}) (.+) \((.+?) Municipality(?:, .*)?\)$", value["text"])
        if not match:
            continue
        code = codes.get(_same(match.group(3)))
        if code in municipalities:
            name = match.group(2).strip()
            rows.append((match.group(1), name, code) if with_code else (name, "parish", "", code))
    return rows


def _towns(towns: str, municipalities: set[str]) -> list[tuple]:
    rows = []
    for value in _values(towns, "BY1"):
        match = re.match(r"^(\d{3})-\d{5} (.+)$", value["text"])
        if match and match.group(1) in municipalities and not NOT_PLACES.search(match.group(2)):
            rows.append((match.group(2).strip(), "town", "", match.group(1)))
    return rows


def shape(postcodes: str, residents: str, parishes: str, towns: str, municipalities: set[str]) -> pd.DataFrame:
    """One row per place and municipality: place, kind, postcode (if any) and area_code.

    ``residents`` is the file of residents by municipality and postcode. A parish and a town of the same name in the same municipality are one row of kind
    "parish and town".
    """
    codes = municipality_codes(postcodes)
    held = pd.DataFrame(
        [*_postcodes(postcodes, residents, municipalities), *_parishes(parishes, codes, municipalities),
         *_towns(towns, municipalities)], columns=COLUMNS)
    if held.empty:
        raise Bad("no place was read from the three lists")
    local = held[held.kind != "postcode"]
    both = (local.groupby(["place", "area_code"]).kind.agg(lambda kinds: " and ".join(sorted(set(kinds)))))
    local = both.reset_index()
    local["kind"] = local.kind.replace({"town and parish": "parish and town"})
    local["postcode"] = ""
    found = pd.concat([held[held.kind == "postcode"], local[COLUMNS]], ignore_index=True)
    return found.drop_duplicates().sort_values(["place", "postcode", "area_code"]).reset_index(drop=True)


def check(places: pd.DataFrame, municipalities: set[str]) -> None:
    """Every place lies in one of the municipalities, and each kind is present and listed once."""
    if list(places.columns) != COLUMNS:
        raise Bad(f"the places have the columns {list(places.columns)}")
    if places.duplicated().any():
        raise Bad("a place is listed twice")
    if not set(places.area_code) <= municipalities:
        raise Bad(f"places lie in unknown municipalities: {sorted(set(places.area_code) - municipalities)}")
    missing = set(KINDS) - set(places.kind)
    if missing:
        raise Bad(f"no place of the kind {sorted(missing)} was read")
    if not places.postcode[places.kind == "postcode"].str.fullmatch(r"\d{4}").all():
        raise Bad("a postcode is not four digits")
    reached = set(places.area_code)
    if reached != municipalities:
        raise Bad(f"no place lies in {sorted(municipalities - reached)}")
