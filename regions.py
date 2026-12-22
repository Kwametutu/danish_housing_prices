"""A list of every municipality is shown one part of the country at a time.

Ninety-eight rows are too many to read. Above such a list the reader picks parts of the country
(the groups the area box uses, ``housing.GROUPS``); none picked lists them all. A rank or a place
in the list stays the one among all 98, so a short list never claims "number 1" for the best of
one region. Until the reader picks, the list shows the part of the country the chosen area lies
in; a pick is kept across pages (a widget not drawn in a rerun loses its state, so the pick is
also held under a key of its own).
"""

import streamlit as st

import housing
from i18n import t

KEY, HELD = "listed", "listed_held"


def parts(data, codes) -> list[str]:
    """The keys of ``housing.GROUPS`` that hold at least one of these municipalities, in that order."""
    held = {data.groups.get(c) for c in codes}
    return [key for key, name in housing.GROUPS.items() if name in held]


def part_of(data, code: str) -> str | None:
    """The key of the part of the country a municipality lies in; None for a wider area."""
    return next((key for key, name in housing.GROUPS.items() if data.groups.get(code) == name), None)


def _picked() -> None:
    st.session_state[HELD] = list(st.session_state.get(KEY) or [])


def reset() -> None:
    """Back to the chosen area's part of the country, with the other choices "Reset all choices" restores."""
    for key in (KEY, HELD):
        st.session_state.pop(key, None)


def rows(data, order: list[str], area: str) -> list[int]:
    """Draw the choice above a list of municipalities in ``order``; return the positions to show."""
    options = parts(data, order)
    home = part_of(data, area) if data.levels.get(area) == "municipality" else None
    held = st.session_state.get(HELD, [home] if home else [])
    st.session_state[KEY] = [p for p in held if p in options]
    chosen = st.pills(t("Show the municipalities of (none means all of Denmark)"), options,
                      format_func=lambda key: t(housing.GROUPS[key]), selection_mode="multi",
                      key=KEY, on_change=_picked)
    if not chosen:
        return list(range(len(order)))
    names = {housing.GROUPS[key] for key in chosen}
    shown = [i for i, code in enumerate(order) if data.groups.get(code) in names]
    st.caption(t("Showing {shown} of the {total} municipalities. Places are among all {total}. Clear the choice to list them all.",
                 shown=len(shown), total=len(order)))
    return shown


def height(shown: list[int], most: int = 11) -> int:
    """A list's height in px: every row when they fit, else ``most`` rows and the rest scroll; no empty rows."""
    return 38 + 35 * min(len(shown), most) + 2


def shade(order: list[str], shown: list[int], area: str) -> dict[int, str] | None:
    """The chosen area's row in the shorter list, for ``theme.table``'s ``shade``."""
    kept = [order[i] for i in shown]
    return {kept.index(area): "area"} if area in kept else None
