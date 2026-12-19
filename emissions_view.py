"""Greenhouse gas emissions per resident: one chart for each source, on one scale, never joined."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import emissions
import i18n
import theme
from i18n import mark, t

SECTORS = {
    "transportation": mark("transport by road, rail, sea and air"),
    "power": mark("electricity generation"),
    "buildings": mark("heating and other fuel use in buildings"),
    "manufacturing": mark("industry"),
    "agriculture": mark("agriculture"),
    "waste": mark("waste and wastewater"),
    "mineral-extraction": mark("quarrying and mining"),
    "fossil-fuel-operations": mark("oil and gas operations"),
    "fluorinated-gases": mark("fluorinated gases"),
}
# Source -> the chart's heading and what a reader must know before reading it.
LOOK = {
    "klimaregnskabet": (
        mark("The municipality’s greenhouse gas emissions per resident, KL’s climate accounts"),
        mark("The accounts KL, the association of the municipalities, publishes for each of them (CC BY 4.0, "
             "retrieved {retrieved}). Emissions from the municipality’s area, with heat and electricity counted "
             "where they are used. This is not what residents’ households cause by what they buy. The dotted "
             "upright line marks {changed}, when KL changed how it divides fuel between heat and power: do not "
             "read a change across it as a change in emissions alone. Residents: Statistics Denmark, 1 October. "
             "Calculation: this dashboard."),
    ),
    "climate_trace": (
        mark("Estimated greenhouse gas emissions in the municipality per resident"),
        mark("Estimates by Climate TRACE’s own model, not an official inventory (data version {version}, "
             "CC BY 4.0). Each source counts where it stands, so an airport or a power station raises its "
             "municipality’s figure. This is not what residents’ households cause by what they buy. Forests and "
             "land taking up carbon are taken off. Residents: Statistics Denmark, 1 October. Calculation: this "
             "dashboard. There are no figures by municipality before {first}."),
    ),
}


def _series(data, source: str, code: str) -> pd.Series:
    """One line: tonnes per resident by year; the typical municipality is the middle figure of them all."""
    facts = data.emissions[data.emissions.source == source]
    if code == area_profile.MEDIAN:
        return facts[facts.area_code.isin(data.towns)].groupby("year").per_resident.median()
    return facts[facts.area_code == code].set_index("year").per_resident.sort_index()


def _lines(data, pick, source: str) -> list:
    found = []
    for code, name, shade, dash in area_profile.compared_lines(data, pick):
        values = _series(data, source, code)
        if len(values):
            found.append((name, values, shade, dash))
    return found


def _scale(drawn: dict) -> list[float]:
    """One scale for every source, from zero (or below it), so the charts can be read side by side."""
    values = pd.concat([values for lines in drawn.values() for _, values, _, _ in lines])
    low, high = min(0.0, values.min()), max(0.0, values.max())
    room = 0.06 * (high - low)
    return [low - room if low < 0 else 0.0, high + room]


def _chart(found: list, scale: list[float], changed: int | None = None) -> None:
    figure = go.Figure()
    unit = t("tonnes CO₂e")
    for name, values, shade, dash in found:
        figure.add_trace(go.Scatter(
            x=values.index, y=values, mode="lines+markers", name=name,
            line={"color": shade, "width": 3, "dash": dash},
            marker={"size": 7, "color": shade, "line": {"color": theme.colours()["line"], "width": 1.5}},
            hovertemplate=f"{name}<br>%{{x}}: %{{y:,.1f}} {unit}<extra></extra>"))
    years = sorted({int(year) for _, values, _, _ in found for year in values.index})
    if changed:  # a new method from this year: the line across it is not one series
        # No label on the line: on a phone it ran into the legend. The note under the chart names it.
        figure.add_vline(x=changed - 0.5, line={"color": theme.colours()["grey"], "width": 1.5, "dash": "dot"})
    theme.plot(figure, 300, showlegend=True,
               xaxis={"tickmode": "array", "tickvals": years, "title": None},
               yaxis={"title": {"text": unit}, "tickformat": ",", "range": scale})


def draw(data, pick) -> None:
    """Each source's figures for the chosen municipality, beside Denmark and the areas compared."""
    if data.levels[pick.area] != "municipality":
        return
    drawn = {source.name: _lines(data, pick, source.name) for source in emissions.SOURCES}
    if not any(drawn.values()):
        return
    theme.section(t("Greenhouse gas emissions"), "climate")
    name, scale = data.names[pick.area], _scale(drawn)
    st.caption(t("Two sources that measure in different ways, on the same scale. Read each chart on its own; "
                 "do not join them into one trend."))
    for source in emissions.SOURCES:
        heading, note = LOOK[source.name]
        st.markdown(f"**{t(heading)}**")
        _chart(drawn[source.name], scale, emissions.KL_METHOD_FROM if source == emissions.KL else None)
        facts = data.emissions[(data.emissions.source == source.name) & (data.emissions.area_code == pick.area)]
        newest = facts.sort_values("year").iloc[-1]
        if pd.notna(newest.top_sector):
            st.markdown(t("Largest source in {name} in {year}: {sector}, {share}% of what was emitted there.",
                          name=name, year=int(newest.year), sector=t(SECTORS[newest.top_sector]),
                          share=i18n.number(float(newest.top_share), 0)))
        said = data.emission_sources[source.name]
        st.caption(t(note, version=said.get("data_version", ""), first=source.years[0],
                     retrieved=i18n.day(said["retrieved"]), changed=emissions.KL_METHOD_FROM))
