"""Home types and holiday homes: what kind of homes an area has, and how that has moved.

Everything comes from Statistics Denmark's table BOL101, a count of every dwelling and holiday
home in the building register on 1 January (``context.home_stock``).
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import theme
import views

# What the trend can show: key -> (title, axis unit).
TREND = {
    "detached_homes": ("Detached houses", "% of homes"),
    "terraced_homes": ("Terraced and semi-detached houses", "% of homes"),
    "flats": ("Flats", "% of homes"),
    "holiday_homes": ("Holiday homes", "% of dwellings"),
    "empty_homes": ("Homes with no one registered", "% of homes"),
}
MIX = [("detached_homes", "Detached"), ("terraced_homes", "Terraced"), ("flats", "Flats")]
GAP = "The table has no figures for 2021 and 2022: lines join 2020 to 2023 and bars leave a gap."


@st.cache_data(show_spinner=False)
def by_year(version: str, stock: pd.DataFrame) -> pd.DataFrame:
    """Each measure for each area and year, one row per area and year."""
    parts = []
    for year in sorted(stock.year.unique()):
        shares = pd.DataFrame(context.home_shares(stock, int(year)))
        parts.append(shares.assign(year=int(year)).rename_axis("area_code").reset_index())
    return pd.concat(parts, ignore_index=True)


def counts(data, code: str) -> pd.DataFrame:
    """Homes, and holiday homes with and without a resident, by year for one area."""
    part = data.stock[data.stock.area_code == code]
    holiday = part[part.type == "holiday"].pivot_table(
        index="year", columns="lived_in", values="homes", aggfunc="sum")
    return pd.DataFrame({
        "homes": part[part.type != "holiday"].groupby("year").homes.sum(),
        "with_resident": holiday.get("yes"),
        "without_resident": holiday.get("no"),
    }).dropna(how="all")


def _lines(pick) -> list[tuple[str, str, str]]:
    colour = theme.colours()
    lines = [(pick.area, colour["area"], "solid")]
    if pick.other:
        lines.append((pick.other, colour["other"], "solid"))
    if "000" not in (pick.area, pick.other):
        lines.append(("000", colour["grey"], "dot"))
    return lines


def cards(data, pick) -> None:
    """The headline counts and shares, each beside Denmark's."""
    latest = int(data.stock.year.max())
    mine = counts(data, pick.area).loc[latest]
    country = lambda key: area_profile.value(data, "000", key)
    holiday = mine.with_resident + mine.without_resident
    with st.container(key="cards_homes"):
        st.metric(f"Homes, 1 January {latest}", f"{mine.homes:,.0f}",
                  f"Holiday homes are counted apart: {holiday:,.0f}", delta_color="off",
                  delta_arrow="off", border=True,
                  help="Dwellings in the building register, not holiday homes.")
        for key, label in (("detached_homes", "Detached houses"), ("flats", "Flats")):
            share = area_profile.value(data, pick.area, key)
            st.metric(label, area_profile.text(share, 1) + ("% of homes" if share is not None else ""),
                      f"Denmark: {area_profile.text(country(key), 1)}%", delta_color="off",
                      delta_arrow="off", border=True, help=context.BY_KEY[key].help)
        share = area_profile.value(data, pick.area, "holiday_homes")
        st.metric("Holiday homes", f"{holiday:,.0f}",
                  f"{area_profile.text(share, 1)}% of dwellings (Denmark: "
                  f"{area_profile.text(country('holiday_homes'), 1)}%)",
                  delta_color="off", delta_arrow="off", border=True,
                  help=context.BY_KEY["holiday_homes"].help)


def mix(data, pick) -> None:
    """The kinds of home in the area, beside the other area and Denmark."""
    figure = go.Figure()
    for code, shade, _ in _lines(pick):
        values = [area_profile.value(data, code, key) for key, _ in MIX]
        figure.add_trace(go.Bar(
            y=[label for _, label in MIX], x=values, name=data.names[code], orientation="h",
            marker={"color": shade, "cornerradius": 3},
            hovertemplate="%{y}: %{x:.1f}% of homes<extra>" + data.names[code] + "</extra>",
        ))
    theme.plot(figure, 90 + 75 * len(figure.data), barmode="group", bargap=0.25,
               xaxis={"ticksuffix": "%", "rangemode": "tozero"}, yaxis={"autorange": "reversed"})
    st.caption("Share of all homes. Student homes, residential communities and other "
               "buildings make up the rest. Holiday homes are counted separately below.")


def trend(data, pick) -> None:
    """One measure over the years for the area, the other area and Denmark."""
    key = st.pills(
        "Show", list(TREND), format_func=lambda k: TREND[k][0], default="detached_homes",
        required=True, key="home_trend", bind="query-params", persist_state="session",
    )
    title, unit = TREND[key]
    years = by_year(views.data_version(), data.stock)
    figure = go.Figure()
    for code, shade, dash in _lines(pick):
        part = years[years.area_code == code].sort_values("year")
        figure.add_trace(go.Scatter(
            x=part.year, y=part[key], name=data.names[code], mode="lines+markers",
            line={"color": shade, "width": 2.5, "dash": dash}, marker={"size": 7},
            hovertemplate="%{x}: %{y:.1f}%<extra>" + data.names[code] + "</extra>",
        ))
    theme.plot(figure, 300, hovermode="x unified", xaxis={"dtick": 2, "tickformat": "d"},
               yaxis={"ticksuffix": "%", "title": {"text": unit}, "rangemode": "tozero"})
    mine = years[years.area_code == pick.area].set_index("year")[key].dropna()
    if len(mine) > 1:
        first, last = int(mine.index.min()), int(mine.index.max())
        change = round(mine[last], 1) - round(mine[first], 1)
        words = ("the same as" if round(change, 1) == 0 else
                 f"{abs(change):.1f} percentage points {'higher' if change > 0 else 'lower'} than")
        st.caption(f"{title} in {data.names[pick.area]}: {mine[last]:.1f}% in {last}, {words} in "
                   f"{first} ({mine[first]:.1f}%). {GAP}")


def holiday_counts(data, pick) -> None:
    """Holiday homes in the area by year, with and without a resident."""
    colour = theme.colours()
    frame = counts(data, pick.area).dropna(subset=["with_resident", "without_resident"])
    if frame.empty or (frame.with_resident + frame.without_resident).max() == 0:
        st.caption(f"The building register lists no holiday homes in {data.names[pick.area]}.")
        return
    figure = go.Figure()
    for column, label, shade in (("without_resident", "No one registered there", colour["area"]),
                                 ("with_resident", "A resident registered there", colour["third"])):
        figure.add_trace(go.Bar(
            x=frame.index, y=frame[column], name=label, marker={"color": shade},
            hovertemplate="%{x}: %{y:,.0f}<extra>" + label + "</extra>",
        ))
    theme.plot(figure, 280, barmode="stack", bargap=0.2, hovermode="x unified",
               xaxis={"dtick": 2, "tickformat": "d"}, yaxis={"tickformat": ",d"})
    latest = int(frame.index.max())
    both = frame.with_resident[latest] + frame.without_resident[latest]
    st.caption(f"Holiday homes in {data.names[pick.area]} on 1 January, by whether anyone is "
               f"registered as living there. In {latest}, {frame.with_resident[latest] / both * 100:.1f}% "
               f"had a resident. {GAP}")


def holiday_map(data, pick) -> None:
    """Every municipality by the share of its dwellings that are holiday homes."""
    colour = theme.colours()
    frame = data.facts.reindex(data.towns)["holiday_homes"].dropna()
    ramp = [[i / 5, c] for i, c in enumerate(colour["ramp"])]
    figure = go.Figure(go.Choropleth(
        geojson=data.geo, locations=frame.index, z=frame, colorscale=ramp,
        marker={"line": {"color": colour["line"], "width": 0.8}},
        text=[data.names[c] for c in frame.index],
        hovertemplate="%{text}<br>Holiday homes: %{z:.1f}% of dwellings<extra></extra>",
        colorbar={"orientation": "h", "thickness": 10, "len": 0.7, "y": -0.04,
                  "title": {"text": "Holiday homes, % of dwellings", "side": "top"}},
    ))
    if pick.area in frame.index:
        figure.add_choropleth(
            geojson=data.geo, locations=[pick.area], z=[0], showscale=False, hoverinfo="skip",
            colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
            marker={"line": {"color": colour["other"], "width": 3}},
        )
    figure.update_geos(fitbounds="geojson", visible=False, bgcolor="rgba(0,0,0,0)",
                       projection_type="mercator")
    figure.update_layout(height=420, margin={"l": 0, "r": 0, "t": 0, "b": 0},
                         paper_bgcolor="rgba(0,0,0,0)", dragmode=False)
    st.plotly_chart(figure, config={"displayModeBar": False, "scrollZoom": False})


def ranked(data, pick) -> str:
    """The ten municipalities with the most holiday homes for their size, and the chosen one."""
    latest = int(data.stock.year.max())
    now = data.stock[(data.stock.year == latest) & data.stock.area_code.isin(data.towns)]
    holiday = now[now.type == "holiday"].groupby("area_code").homes.sum()
    frame = data.facts.reindex(data.towns)[["holiday_homes", "holiday_lived_in"]].dropna(
        subset=["holiday_homes"]).sort_values("holiday_homes", ascending=False)
    order = list(frame.index)
    shown = order[:10]
    if pick.area in order and pick.area not in shown:
        shown.append(pick.area)
    rows = ["| Municipality | Holiday homes | % of dwellings | With a resident |",
            "|:---|---:|---:|---:|"]
    for code in shown:
        name = f":blue[●] **{data.names[code]}**" if code == pick.area else data.names[code]
        row = frame.loc[code]
        rows.append(f"| {order.index(code) + 1}. {name} | {holiday.get(code, 0):,.0f} | "
                    f"{area_profile.text(row.holiday_homes, 1)}% | "
                    f"{area_profile.text(row.holiday_lived_in, 1)}% |")
    return "\n".join(rows)


def draw(data, pick) -> None:
    name = data.names[pick.area]
    st.markdown(f"#### What kind of homes are in {name}?")
    if pick.area not in set(data.stock.area_code):
        st.info(f"The building register has no counts for {name}. Pick another area.")
        return
    cards(data, pick)
    theme.section("Types of home", "homes", "home_work")
    mix(data, pick)
    theme.section("How it has changed since 2010", "homes", "timeline")
    trend(data, pick)
    theme.section("Holiday homes", "homes", "cottage")
    holiday_counts(data, pick)
    holiday_map(data, pick)
    st.markdown(ranked(data, pick))
    st.caption(
        "A holiday home with a resident registered is one where someone lives, at least on paper. "
        "The count is of buildings, not of how often they are used or let.\n\n"
        "Source: Statistics Denmark, table BOL101 (the building register on 1 January).")
