"""Parish by parish: the finest figures the page has, beside the municipality and Denmark."""

import html

import pandas as pd
import streamlit as st

import i18n
import parishes
import theme
from i18n import mark, t

# Measure -> (label, decimals). Each label is followed by the year of its newest figure.
LABELS = {
    "population": (mark("Residents"), 0),
    "age": (mark("Average age"), 1),
    "employed": (mark("In work, % of residents aged 15 and over"), 1),
    "higher": (mark("With higher education, % of residents aged 15 and over"), 1),
    "jobs": (mark("Jobs per 100 residents in work"), 0),
}


def _figure(value, decimals: int) -> str:
    return "—" if value is None or pd.isna(value) else i18n.number(float(value), decimals)


def _open_profile() -> None:
    st.session_state["view"] = "profile"


def note(data, area: str, view: str, where) -> None:
    """Under the Area list, after a parish was picked there: the figures are far from where the reader is."""
    picked = st.session_state.get("parish_picked")
    held = data.parishes[(data.parishes.parish == picked) & (data.parishes.area_code == area)]
    if held.empty:
        return
    name = held["name"].iloc[0]
    if view == "profile":
        where.caption(t("The figures for {name} parish are at the end of this page.", name=name))
    else:
        where.button(t("See the figures for {name} parish", name=name), on_click=_open_profile,
                     key="open_parish")


def draw(data, pick) -> None:
    """The parishes of the chosen municipality: one in detail, and all of them in a sortable table."""
    if data.levels[pick.area] != "municipality":
        return
    held = data.parishes[data.parishes.area_code == pick.area].sort_values("name")
    if held.empty:
        return
    name = data.names[pick.area]
    theme.section(t("Parish by parish in {name}", name=name), "people")
    names = dict(zip(held.parish, held["name"]))
    if st.session_state.get("parish") not in names:
        st.session_state.pop("parish", None)
    parish = st.selectbox(t("Parish"), list(names), format_func=names.get, key="parish", index=None,
                          placeholder=t("Choose a parish"), persist_state="session")
    facts = data.parish_facts
    mine = facts[facts.parish.isin(names)]
    whole, country = (parishes.together(facts, set(which)) for which in (names, data.parishes.parish))
    if parish:
        of_parish = mine[mine.parish == parish].set_index(["measure", "year"])
        tiles = []
        for measure, (label, decimals) in LABELS.items():
            if measure not in of_parish.index.get_level_values("measure"):
                continue
            series = of_parish.loc[measure]
            first, last = series.index.min(), series.index.max()
            then, now = (parishes.shown(series.value[y], series.base[y], measure) for y in (first, last))
            notes = [f"{first}: {_figure(then, decimals)}"]
            # A total of residents beside a single parish says nothing.
            if measure != "population":
                for whose, held_by in ((name, whole), (t("All Denmark"), country)):
                    if (measure, last) in held_by.index:
                        notes.append(f"{whose}: {_figure(held_by.value[(measure, last)], decimals)}")
            tiles.append(
                f'<div class="tile" style="--accent:{theme.ACCENTS["people"]}">'
                f'<div class="name">{html.escape(t(label))} ({last})</div>'
                f'<div class="value">{_figure(now, decimals)}</div>'
                f'<div class="note">{"<br>".join(html.escape(note) for note in notes)}</div></div>')
        st.markdown(f'<div class="tiles">{"".join(tiles)}</div>', unsafe_allow_html=True)
    with st.expander(t("All {count} parishes in {name}", count=len(names), name=name)):
        # One measure at a time, ranked: every figure fits a phone, and the order is the point.
        measure = st.selectbox(t("Compare the parishes on"), list(LABELS), index=2,
                               format_func=i18n.held(lambda key: t(LABELS[key][0])), key="parish_measure",
                               persist_state="session")
        label, decimals = LABELS[measure]
        series = mine[mine.measure == measure]
        newest = series[series.year == series.year.max()]
        values = {row.parish: parishes.shown(row.value, row.base, measure) for row in newest.itertuples()}
        short = {"population": t("Residents"), "age": t("Average age"), "employed": t("In work, %"),
                 "higher": t("Higher education, %"), "jobs": t("Jobs per 100 in work")}[measure]
        frame = pd.DataFrame({t("Parish"): [names[code] for code in names],
                              short: pd.to_numeric(pd.Series([values.get(code) for code in names]), errors="coerce")})
        frame = frame.sort_values(short, ascending=False, na_position="last").reset_index(drop=True)
        theme.table(frame, {short: "localized" if decimals == 0 else f"%.{decimals}f"})
    st.caption(t(
        "A parish with fewer than {count} residents behind a figure shows no share or average. The municipality "
        "and Denmark are added up from the same parish counts, so they can differ a little from the figures "
        "above. A parish across a border counts in one municipality. Figures: Statistics Denmark.",
        count=parishes.MIN_BASE))
