"""Home types and holiday homes: what kind of homes an area has, and how that has moved.

Everything comes from Statistics Denmark's table BOL101, a count of every dwelling and holiday
home in the building register on 1 January (``context.home_stock``).
"""

import dataclasses

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import device
import i18n
import regions
import theme
import views
from i18n import mark, t

# What the trend can show: key -> (title, axis unit).
TREND = {
    "detached_homes": (mark("Detached houses"), mark("% of homes")),
    "terraced_homes": (mark("Terraced and semi-detached houses"), mark("% of homes")),
    "flats": (mark("Flats"), mark("% of homes")),
    "holiday_homes": (mark("Holiday homes"), mark("% of dwellings")),
    "empty_homes": (mark("Homes with no one registered"), mark("% of homes")),
}
MIX = [("detached_homes", mark("Detached")), ("terraced_homes", mark("Terraced")), ("flats", mark("Flats"))]
GAP = mark("The table has no figures for 2021 and 2022, so lines join 2020 to 2023 and bars leave a gap.")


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


def _lines(data, pick) -> list[tuple[str, str, str, str]]:
    return area_profile.compared_lines(data, pick)


def of_year(data, year: int):
    """The data with the home shares of one year, counted from that year's register."""
    facts = data.facts.copy()
    for key, shares in context.home_shares(data.stock, year).items():
        facts[key] = shares.reindex(facts.index)
    return dataclasses.replace(data, facts=facts)


def cards(data, pick, year: int) -> None:
    """The headline counts and shares, each beside Denmark's."""
    mine = counts(data, pick.area).loc[year]
    country = lambda key: area_profile.value(data, "000", key)
    holiday = mine.with_resident + mine.without_resident
    with st.container(key="cards_homes"):
        st.metric(t("Homes, 1 January {year}", year=year), i18n.number(mine.homes),
                  t("Holiday homes, counted separately: {count:,.0f}", count=holiday), delta_color="off",
                  delta_arrow="off", border=True,
                  help=t("Dwellings in the building register, not holiday homes."))
        for key, label in (("detached_homes", mark("Detached houses")), ("flats", mark("Flats"))):
            share = area_profile.value(data, pick.area, key)
            st.metric(t(label), area_profile.with_unit(area_profile.text(share, 1), "% of homes")
                      if share is not None else area_profile.text(share, 1),
                      t("Denmark: {share}%", share=area_profile.text(country(key), 1)), delta_color="off",
                      delta_arrow="off", border=True, help=t(context.BY_KEY[key].help))
        share = area_profile.value(data, pick.area, "holiday_homes")
        st.metric(t("Holiday homes"), i18n.number(holiday),
                  t("{share}% of dwellings (Denmark: {country}%)", share=area_profile.text(share, 1),
                    country=area_profile.text(country("holiday_homes"), 1)),
                  delta_color="off", delta_arrow="off", border=True,
                  help=t(context.BY_KEY["holiday_homes"].help))


def mix(data, pick) -> None:
    """The kinds of home in the area, beside the other area and Denmark."""
    figure = go.Figure()
    for code, name, shade, _ in _lines(data, pick):
        values = [area_profile.value(data, code, key) for key, _ in MIX]
        figure.add_trace(go.Bar(
            y=[t(label) for _, label in MIX], x=values, name=name, orientation="h",
            marker={"color": shade, "cornerradius": 3},
            hovertemplate=t("%{{y}}: %{{x:.1f}}% of homes<extra>{name}</extra>", name=name),
        ))
    theme.plot(figure, 90 + 75 * len(figure.data), barmode="group", bargap=0.25,
               xaxis={"ticksuffix": "%", "rangemode": "tozero"}, yaxis={"autorange": "reversed"})
    st.caption(t("Share of all homes. Student homes, residential communities and other "
                 "buildings make up the rest. Holiday homes are counted separately below."))


def trend(data, pick, chosen: int) -> None:
    """One measure over the years for the area, the other area and Denmark."""
    key = i18n.choose(
        st.pills, t("Show"), list(TREND), names=lambda k: TREND[k][0], default="detached_homes",
        required=True, key="home_trend", persist_state="session",
    )
    title, unit = TREND[key]
    years = by_year(views.data_version(), data.stock)
    figure = go.Figure()
    for code, name, shade, dash in _lines(data, pick):
        if code == area_profile.MEDIAN:
            part = years[years.area_code.isin(data.towns)].groupby("year", as_index=False)[key].median()
        else:
            part = years[years.area_code == code].sort_values("year")
        figure.add_trace(go.Scatter(
            x=part.year, y=part[key], name=name, mode="lines+markers",
            line={"color": shade, "width": 2.5, "dash": dash}, marker={"size": 7},
            hovertemplate=t("%{{x}}: %{{y:.1f}}%<extra>{name}</extra>", name=name),
        ))
    theme.plot(figure, 300, hovermode="x unified", xaxis={"dtick": 2, "tickformat": "d"},
               yaxis={"ticksuffix": "%", "title": {"text": t(unit)}, "rangemode": "tozero"})
    mine = years[years.area_code == pick.area].set_index("year")[key].dropna()
    mine = mine[mine.index <= chosen]  # the sentence is about the period; the chart shows every year
    if len(mine) <= 1:
        st.caption(t(GAP))
    else:
        first, last = int(mine.index.min()), int(mine.index.max())
        change = round(mine[last], 1) - round(mine[first], 1)
        values = {"title": t(title), "name": data.names[pick.area], "now": mine[last], "last": last,
                  "first": first, "then": mine[first], "change": abs(change)}
        if round(change, 1) == 0:
            words = t("{title} in {name}: {now:.1f}% in {last}, the same as in {first} ({then:.1f}%).",
                      title=values["title"], name=values["name"], now=values["now"], last=last, first=first,
                      then=values["then"])
        else:
            words = t("{title} in {name}: {now:.1f}% in {last}, {change:.1f} percentage points higher than in "
                      "{first} ({then:.1f}%)." if change > 0 else
                      "{title} in {name}: {now:.1f}% in {last}, {change:.1f} percentage points lower than in "
                      "{first} ({then:.1f}%).", **values)
        st.caption(f"{words} {t(GAP)}")


def holiday_counts(data, pick, year: int) -> None:
    """Holiday homes in the area by year, with and without a resident."""
    colour = theme.colours()
    frame = counts(data, pick.area).dropna(subset=["with_resident", "without_resident"])
    if frame.empty or (frame.with_resident + frame.without_resident).max() == 0:
        st.caption(t("The building register lists no holiday homes in {name}.", name=data.names[pick.area]))
        return
    figure = go.Figure()
    for column, label, shade in (("without_resident", t("No one registered there"), colour["area"]),
                                 ("with_resident", t("A resident registered there"), colour["third"])):
        figure.add_trace(go.Bar(
            x=frame.index, y=frame[column], name=label, marker={"color": shade},
            hovertemplate="%{x}: %{y:,.0f}<extra>" + label + "</extra>",
        ))
    theme.plot(figure, 280, barmode="stack", bargap=0.2, hovermode="x unified",
               xaxis={"dtick": 2, "tickformat": "d"}, yaxis={"tickformat": ",d"})
    both = frame.with_resident.get(year, 0) + frame.without_resident.get(year, 0)
    words = t(GAP)
    if both:
        words = t("Holiday homes in {name} on 1 January, by whether anyone is "
                  "registered as living there. In {year}, {share:.1f}% had a resident.",
                  name=data.names[pick.area], year=year, share=frame.with_resident[year] / both * 100) + " " + words
    st.caption(words)


def holiday_map(data, pick) -> None:
    """Every municipality by the share of its dwellings that are holiday homes."""
    colour = theme.colours()
    frame = data.facts.reindex(data.towns)["holiday_homes"].dropna()
    ramp = [[i / 5, c] for i, c in enumerate(colour["ramp"])]
    figure = go.Figure(go.Choropleth(
        geojson=data.geo, locations=frame.index, z=frame, colorscale=ramp,
        marker={"line": {"color": colour["line"], "width": 0.8}},
        text=[data.names[c] for c in frame.index],
        hovertemplate=t("%{text}<br>Holiday homes: %{z:.1~f}% of dwellings<extra></extra>"),
        colorbar=theme.legend_bar(t("Holiday homes, % of dwellings"), "%", values=frame),
        **theme.scale_range(frame),
    ))
    if pick.area in frame.index:
        figure.add_choropleth(
            geojson=data.geo, locations=[pick.area], z=[0], showscale=False, hoverinfo="skip",
            colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
            # Thin, and never pale on the dark map, where pale means the top of the scale: 3 px of near-white ink
            # filled Copenhagen and its islets and read as the top price (audit, 22 Dec 2026). Blue is the chosen
            # area's colour; orange is kept for the first compared area.
            marker={"line": {"color": colour["area"] if colour is theme.DARK else colour["ink"], "width": 1.5}},
        )
    figure.update_geos(fitbounds="geojson", visible=False, bgcolor="rgba(0,0,0,0)",
                       projection_type="mercator")
    figure.update_layout(height=device.map_height(*device.COUNTRY_MAP), margin=theme.MAP_MARGIN,
                         paper_bgcolor="rgba(0,0,0,0)", dragmode=False)
    theme.figures(figure)
    theme.describe(t("Map of the municipalities shaded by share of homes of this kind. They are ranked below it."))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False, "scrollZoom": False})


def ranked(data, pick, year: int) -> None:
    """Every municipality by holiday homes for its size, as a table that sorts; the chosen one is shaded."""
    now = data.stock[(data.stock.year == year) & data.stock.area_code.isin(data.towns)]
    holiday = now[now.type == "holiday"].groupby("area_code").homes.sum()
    frame = data.facts.reindex(data.towns)[["holiday_homes", "holiday_lived_in"]].dropna(
        subset=["holiday_homes"]).sort_values("holiday_homes", ascending=False)
    order = list(frame.index)
    table = pd.DataFrame({
        t("Rank"): range(1, len(order) + 1),
        t("Municipality"): [data.names[c] for c in order],
        t("Holiday homes"): [int(holiday.get(c, 0)) for c in order],
        t("% of dwellings"): frame.holiday_homes.round(1).to_numpy(),
        t("% with a resident"): frame.holiday_lived_in.round(1).to_numpy(),
    })
    shown = regions.rows(data, order, pick.area)
    theme.table(table.iloc[shown].reset_index(drop=True),
                {t("Holiday homes"): "localized", t("% of dwellings"): "%.1f", t("% with a resident"): "%.1f"},
                shade=regions.shade(order, shown, pick.area), height=regions.height(shown))


def draw(data, pick) -> None:
    name = data.names[pick.area]
    st.markdown("#### " + t("Home types in {name}", name=name))
    if pick.area not in set(data.stock.area_code):
        st.info(t("The building register has no counts for {name}. Pick another area.", name=name))
        return
    newest = int(data.stock.year.max())
    year = newest if pick.period == views.NEWEST else int(pick.period)
    if year != newest:
        data = of_year(data, year)
    cards(data, pick, year)
    theme.section(t("Types of home"), "homes", "home_work")
    mix(data, pick)
    theme.section(t("How it has changed since 2010"), "homes", "timeline")
    trend(data, pick, year)
    theme.section(t("Holiday homes"), "homes", "cottage")
    holiday_counts(data, pick, year)
    holiday_map(data, pick)
    ranked(data, pick, year)
    st.caption(t(
        "A holiday home with a resident registered is one where someone is registered as living. "
        "The count is of buildings, not of how often they are used or let.\n\n"
        "Source: Statistics Denmark, table BOL101 (the building register on 1 January)."))
