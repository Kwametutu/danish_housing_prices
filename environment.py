"""Small, pure steps behind the map-based measures (``data/reference/environment.csv``).

``scripts/build_environment.py`` and ``scripts/build_sdg_inputs.py`` measure each municipality
on the maps; the steps that need no maps live here, so that they are tested: how a figure is
rolled up to a wider area, which areas are made of municipalities, and how new figures are
added to the published file without touching the ones already there. The source file
(``environment_source.json``) says when each layer was built and which vintage it holds; the
health check watches its date (``checks.MANUAL``).
"""

import datetime as dt
import json
import re
from pathlib import Path

import pandas as pd

COLUMNS = ["area_code", "indicator", "period", "value"]


def area_groups(dim: pd.DataFrame, by_name: dict[str, str], codes) -> dict[str, list[str]]:
    """Each municipality, then each wider area made wholly of municipalities we have.

    ``dim`` has ``area_code`` and ``municipalities`` (names, comma separated); ``by_name`` maps a
    municipality's name to its code. Christiansø is not a municipality and is left out.
    """
    groups = {code: [code] for code in codes}
    for code, members in zip(dim.area_code, dim.municipalities.fillna("")):
        found = [by_name.get(m) for m in members.split(", ") if m and m != "Christiansø"]
        if found and all(found):
            groups[code] = found
    return groups


def rollup(parts: pd.DataFrame, groups: dict[str, list[str]], scale: float = 1.0) -> pd.Series:
    """The figure of each group: its members' weighted sums over their weights, times ``scale``.

    ``parts`` is indexed by municipality with ``weight`` (cells, or area) and ``total`` (the sum
    of figure times weight). A group with a member that has no figure has none: a total made
    from part of its parts looks like a real, smaller figure.
    """
    found = {}
    for code, members in groups.items():
        part = parts.reindex(members)
        if part.weight.notna().all() and part.total.notna().all() and part.weight.sum() > 0:
            found[code] = part.total.sum() / part.weight.sum() * scale
    return pd.Series(found, dtype=float)


def merge(held: pd.DataFrame, new: pd.DataFrame, owned: set[str]) -> pd.DataFrame:
    """``held`` with the measures in ``owned`` replaced by ``new``; every other row as it was.

    A figure published for any other measure is never overwritten (this is what keeps a published
    figure from changing unseen), and a missing value is never written (a dash, not 0).
    """
    clash = sorted(set(new.indicator) - owned)
    if clash:
        raise ValueError(f"these measures are not ours to write: {', '.join(clash)}")
    if new.value.isna().any():
        raise ValueError("a missing value must be left out, not written")
    kept = held[~held.indicator.isin(owned)]
    both = pd.concat([kept, new[COLUMNS]], ignore_index=True)
    return both.sort_values(["indicator", "area_code"], ignore_index=True)[COLUMNS]


# What a layer's record must say. ``basis`` tells how the vintage was read: the year in the layer's
# name or address, or, for a register that is always the current one, the year of the build.
LAYER_FIELDS = ("built", "vintage", "publisher", "licence", "source", "basis", "script")


def year_in(text: str) -> str:
    """The one year (2000-2099) written in a layer's name or address."""
    years = set(re.findall(r"(?<!\d)(20\d\d)(?!\d)", text))
    if not years:
        raise ValueError(f"no year in {text!r}")
    if len(years) > 1:
        raise ValueError(f"more than one year in {text!r}")
    return years.pop()


def update_source(held: dict | None, layers: dict[str, dict]) -> dict:
    """The source record with ``layers`` (measure -> its record) put in; the others stay as they were.

    ``built`` at the top is the date of the oldest layer, so that a layer left out of a rebuild
    is what the health check sees go stale.
    """
    for key, record in layers.items():
        for field in LAYER_FIELDS:
            if not str(record.get(field, "")).strip():
                raise ValueError(f"{key}: the layer has no {field}")
        try:
            dt.date.fromisoformat(record["built"])
        except ValueError:
            raise ValueError(f"{key}: the build date {record['built']!r} is not a date like 2026-12-11") from None
    merged = {**(held or {}).get("layers", {}), **layers}
    ordered = {key: merged[key] for key in sorted(merged)}
    return {"built": min(record["built"] for record in ordered.values()), "layers": ordered}


def write_source(path: Path, layers: dict[str, dict]) -> dict:
    """Put ``layers`` into the source file at ``path`` (made if it is not there yet)."""
    held = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    record = update_source(held, layers)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return record
