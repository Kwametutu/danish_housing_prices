"""What a delivery must pass before it may replace what is published."""

import io

import pandas as pd

import housing
import market


class Refused(Exception):
    """The delivery is not published; what is already published stays."""


DST_COLUMNS = {
    "ej56.csv": ["OMRÅDE", "EJENDOMSKATE", "TAL", "TID", "INDHOLD"],
    "ejen77.csv": ["OMRÅDE", "EJENDOMSKATE", "BNØGLE", "OVERDRAG", "TID", "INDHOLD"],
}
PX_VARIABLES = {
    "bm010": ["prices of completed transactions", "property category", "area", "time"],
    "bm020": ["type of movement", "property category", "area", "time"],
    "bm030": ["property category", "area", "time"],
}
PX_FILES = [f"{table}_{category}.px" for table in PX_VARIABLES for category in market.PROPERTY_CODES]
EXPECTED = [*DST_COLUMNS, "nuts_v1_2007_dk.csv", *PX_FILES]
MISSING = ".."  # how both publishers write "no figure"
NUMBER = r"-?\d+(\.\d+)?"
# Wide bounds: they catch a shifted column or a changed unit, not an unusual market.
BOUNDS = {
    "price_index": (1, 1000),
    "avg_price_dkk_thousand": (10, 100_000),
    "sales_in_price": (0, 200_000),
    "price_per_m2": (500, 300_000),
    "sales": (0, 200_000),
    "days_on_market": (1, 3000),
}
KEY = ["area_code", "property_code", "year", "quarter"]
LOST_VALUES = 0.01  # share of published figures a new delivery may leave blank
HISTORY_REWRITTEN = 0.05  # share of final figures that may change without a person's yes


def _unreadable(values: pd.Series) -> list[str]:
    odd = values[(values != MISSING) & ~values.str.fullmatch(NUMBER)]
    return odd.unique()[:5].tolist()


def responses(raw: dict[str, str]) -> list[str]:
    """Check the files as received; return warnings, raise ``Refused`` on a fault."""
    warnings = []
    absent = [name for name in EXPECTED if name not in raw]
    if absent:
        raise Refused(f"not delivered: {', '.join(absent)}")
    for name in EXPECTED:
        text = raw[name].lstrip("﻿").lstrip()
        if not text or text.startswith("<"):
            raise Refused(f"{name} is empty or a web page, not data")

    for name, columns in DST_COLUMNS.items():
        frame = pd.read_csv(io.StringIO(raw[name].lstrip("﻿")), sep=";", dtype=str)
        lost = [c for c in columns if c not in frame.columns]
        if lost:
            raise Refused(f"{name} has lost the column {', '.join(lost)}")
        new = [c for c in frame.columns if c not in columns]
        if new:
            warnings.append(f"{name} has a new column that is not used: {', '.join(new)}")
        odd = _unreadable(frame.INDHOLD.fillna(""))
        if odd:
            raise Refused(f"{name} holds values that are not numbers: {', '.join(odd)}")
        repeated = frame.duplicated([c for c in columns if c != "INDHOLD"])
        if repeated.any():
            raise Refused(f"{name} gives {int(repeated.sum())} figure(s) twice")

    nuts = raw["nuts_v1_2007_dk.csv"].lstrip("﻿").splitlines()[0].split(";")
    if not {"CODE", "LEVEL", "TITLE"} <= set(nuts):
        raise Refused("nuts_v1_2007_dk.csv has lost a column")

    for name in PX_FILES:
        try:
            cells = market.parse_px(raw[name])
        except (KeyError, ValueError, IndexError) as error:
            raise Refused(f"{name} cannot be read: {error}") from error
        wanted = PX_VARIABLES[name.split("_")[0]]
        if sorted(c for c in cells.columns if c != "value") != sorted(wanted):
            raise Refused(f"{name} no longer holds {', '.join(wanted)}")
        tokens = pd.Series([t.strip('"') for t in market.data_tokens(raw[name])], dtype=str)
        odd = _unreadable(tokens)
        if odd:
            raise Refused(f"{name} holds values that are not numbers: {', '.join(odd)}")
    return warnings


def tables(facts: dict[str, pd.DataFrame], areas: dict[str, set[str]]) -> None:
    """Check the shaped tables: one row per key, every area there, figures plausible."""
    for name, fact in facts.items():
        if fact[KEY].isna().any().any():
            raise Refused(f"{name} has a row with no area, property type or quarter")
        if fact.duplicated(KEY).any():
            raise Refused(f"{name} holds a row twice")
        missing = areas[name] - set(fact.area_code)
        if missing or set(fact.property_code) != set(housing.PROPERTY_TYPES):
            raise Refused(f"{name} is missing areas or property types: {sorted(missing)}")
        for column, (low, high) in BOUNDS.items():
            if column not in fact:
                continue
            values = fact[column].astype("float64")
            bad = fact[(values < low) | (values > high)]
            if len(bad):
                row = bad.iloc[0]
                raise Refused(
                    f"{name}: {len(bad)} {column} outside {low} to {high}, first "
                    f"{row[column]} for area {row.area_code}, {row.year} Q{row.quarter}"
                )


def compare(name: str, held: pd.DataFrame, new: pd.DataFrame, accept_revisions: bool) -> pd.DataFrame:
    """Hold a new table against the published one and list every figure that changed.

    Raises ``Refused`` when rows or figures vanish, when the newest quarter is older,
    or when much of the settled history differs and no one has accepted that.
    """
    order = lambda f: (f.year * 4 + f.quarter).max()
    if len(new) < len(held):
        raise Refused(f"{name} has {len(new)} rows, fewer than the {len(held)} published")
    if order(new) < order(held):
        raise Refused(f"{name} ends on an older quarter than what is published")
    old, now = held.set_index(KEY), new.set_index(KEY)
    gone = old.index.difference(now.index)
    if len(gone):
        raise Refused(f"{name}: {len(gone)} published rows vanished")
    now = now.loc[old.index]
    final = ~old.preliminary.astype(bool)
    changes = []
    for measure in (c for c in old.columns if c in now.columns and c != "preliminary"):
        before = pd.to_numeric(old[measure]).astype("float64")
        after = pd.to_numeric(now[measure]).astype("float64")
        had = before.notna()
        blanked = int((had & after.isna()).sum())
        if blanked > LOST_VALUES * had.sum():
            raise Refused(f"{name}: {blanked} published {measure} figures are now missing")
        differs = had & ((before - after).abs() > 1e-9) | (had & after.isna())
        rewritten = int((differs & final).sum())
        if rewritten > HISTORY_REWRITTEN * max(int((had & final).sum()), 1) and not accept_revisions:
            raise Refused(
                f"{name}: {rewritten} settled {measure} figures changed. If the publisher "
                "meant it, run again with --accept-revisions"
            )
        changed = pd.DataFrame({"old": before[differs], "new": after[differs]}).reset_index()
        changed.insert(0, "table", name)
        changed.insert(5, "measure", measure)
        changes.append(changed)
    return pd.concat(changes, ignore_index=True)
