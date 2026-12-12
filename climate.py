"""The weather an area has had, from DMI's records, and what DMI expects ahead."""

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import theme
import weather

CARDS = ("temperature", "rain", "sunshine", "frost_days")
UNITS = {"temperature": " °C", "rain": " mm", "sunshine": " hours", "frost_days": " days"}
# How a difference from Denmark is said: (when higher, when lower).
WORDS = {"temperature": ("warmer", "colder"), "rain": ("more", "less"),
         "sunshine": ("more", "fewer"), "frost_days": ("more", "fewer")}
# The years the yearly bars are measured against.
USUAL = (1992, 2020)
SCENARIOS = {"low": "Low emissions", "medium": "Medium emissions", "high": "Very high emissions"}
PERIODS = {"2041-2070": "Around 2055", "2071-2100": "Around 2085"}
ALL_PERIODS = ("1981-2010", "2011-2040", "2041-2070", "2071-2100")
# measure -> (heading, unit of the change, decimals, what it can mean for a home)
AHEAD = {
    "temperature": ("Average temperature", "°C", 1,
                    "Less to pay for heating, warmer rooms in summer."),
    "rain": ("Rain and snow in a year", "%", 0,
             "More water for roofs, gutters and drains to carry away."),
    "cloudbursts": ("Cloudbursts", "%", 0,
                    "Sudden heavy rain can flood basements and low-lying ground. Ask about past floods."),
    "heatwave_days": ("Heatwave days a year", "days", 1,
                      "Top floors and large south-facing windows get hot."),
    "frost_days": ("Days with frost a year", "days", 0,
                   "Less frost wear on pipes, paving and brickwork."),
}
RETRIEVED = "11 December 2026"  # when scripts/build_outlook.py last read the Climate Atlas
VERSION = "v2025a"


def usual_difference(years: pd.Series) -> pd.Series:
    """Each year's figure less the average of the usual years."""
    return years - years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()


def _years(data, code: str, measure: str) -> pd.Series:
    rows = data.weather[(data.weather.area_code == code) & (data.weather.measure == measure)]
    return rows.set_index("year").value.sort_index()


def _against_denmark(data, code: str, key: str) -> str | None:
    mine = area_profile.value(data, code, key)
    country = area_profile.value(data, "000", key)
    if code == "000" or mine is None or country is None:
        return None
    decimals = context.BY_KEY[key].decimals
    gap = round(mine - country, decimals)
    if not gap:
        return "same as Denmark"
    return difference(key, gap, decimals)


def difference(key: str, gap: float, decimals: int) -> str:
    """A gap to Denmark in words: "1 day fewer than Denmark"."""
    amount = f"{abs(gap):,.{area_profile.digits(gap, decimals)}f}"
    unit = UNITS[key][:-1] if amount == "1" and UNITS[key].endswith("s") else UNITS[key]
    return f"{amount}{unit} {WORDS[key][gap < 0]} than Denmark"


def story(years: pd.Series, name: str) -> str | None:
    """How much warmer the latest ten years were than the first ten on record."""
    if len(years) < 2 * weather.AVERAGED:
        return None
    first, last = years.iloc[: weather.AVERAGED], years.iloc[-weather.AVERAGED:]
    gap = last.mean() - first.mean()
    direction = "warmer" if gap > 0 else "colder"
    return (
        f"In {last.index[0]}-{last.index[-1]}, the average temperature was **{last.mean():.1f} °C** in "
        f"{name}, **{abs(gap):.1f} °C {direction}** than {first.index[0]} to {first.index[-1]}."
    )


def rain_story(years: pd.Series, name: str) -> str:
    """The latest ten years' rain against the usual."""
    usual = years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()
    last = years.iloc[-weather.AVERAGED:]
    gap = (last.mean() / usual - 1) * 100
    against = ("about the same as the 1992-2020 average" if abs(gap) < 1
               else f"**{abs(gap):.0f}% {'more' if gap > 0 else 'less'}** than usual")
    return (f"From {last.index[0]} to {last.index[-1]}, {name} had {last.mean():,.0f} mm of rain and snow a year, "
            f"{against}.")


def years_table(temperatures: pd.Series, rain: pd.Series) -> str:
    """The two charts' figures, newest year first."""
    rows = ["| Year | Temperature, °C | Rain and snow, mm |", "|:---|---:|---:|"]
    for year in sorted(set(temperatures.index) | set(rain.index), reverse=True):
        warm, wet = temperatures.get(year), rain.get(year)
        rows.append(f"| {year} | {area_profile.text(warm, 1)} | {area_profile.text(wet, 0)} |")
    return "\n".join(rows)


def draw_weather(data, pick) -> None:
    code, name = pick.area, data.names[pick.area]
    st.markdown(f"#### The weather in {name}")
    temperatures = _years(data, code, "temperature")
    if temperatures.empty:
        st.info("DMI publishes weather for municipalities and for Denmark as a whole. Pick a municipality under Area.")
        return
    words = story(temperatures, name)
    if words:
        st.markdown(words)
    with st.container(key="cards_weather"):
        for key in CARDS:
            indicator = context.BY_KEY[key]
            mine = area_profile.value(data, code, key)
            st.metric(
                indicator.label,
                area_profile.text(mine, indicator.decimals) + (UNITS[key] if mine is not None else ""),
                _against_denmark(data, code, key), delta_color="off", delta_arrow="off",
                border=True, help=indicator.help,
            )
    st.caption(f"Yearly figures, averaged over {data.periods.get('temperature', '')}.")

    theme.section("Yearly temperature compared with the 1992-2020 average", "climate", "device_thermostat")
    gap = usual_difference(temperatures)
    figure = go.Figure(go.Bar(
        x=gap.index, y=gap,
        marker={"color": ["#d6455d" if g > 0 else "#2f7ed8" for g in gap], "cornerradius": 3},
        customdata=temperatures,
        hovertemplate="%{x}: %{customdata:.1f} °C, %{y:+.1f} °C from usual<extra></extra>",
    ))
    theme.plot(figure, 260, table=False, showlegend=False, bargap=0.18,
               yaxis={"ticksuffix": " °C", "tickformat": "+.1f", "zeroline": True})
    st.caption(f"Red bars are warmer than the {USUAL[0]}-{USUAL[1]} average; blue bars are colder.")

    rain = _years(data, code, "rain")
    if not rain.empty:
        theme.section("Rain and snow each year, mm", "climate", "rainy")
        st.markdown(rain_story(rain, name))
        colour = theme.colours()
        figure = go.Figure(go.Bar(
            x=rain.index, y=rain, marker={"color": colour["area"], "cornerradius": 3},
            hovertemplate="%{x}: %{y:,.0f} mm<extra></extra>",
        ))
        usual = rain[(rain.index >= USUAL[0]) & (rain.index <= USUAL[1])].mean()
        # No label on the chart: on a phone it covered the early years.
        figure.add_hline(y=usual, line={"color": colour["ink"], "width": 2, "dash": "dot"})
        theme.plot(figure, 230, table=False, showlegend=False, bargap=0.18, yaxis={"tickformat": ",.0f"})
        st.caption(f"Dotted line: the average of {usual:,.0f} mm for "
                   f"{USUAL[0]} to {USUAL[1]}.")
    with st.expander("Show as a table"):
        st.markdown(years_table(temperatures, rain))
    st.caption("Source: DMI's climate data (CC BY 4.0); the comparisons are ours.")


def signed(value: float, unit: str, decimals: int) -> str:
    """A change as written on a tile: +1.5 °C, -26 days, +6%."""
    number = f"{value:+,.{area_profile.digits(value, decimals)}f}"
    if float(number.replace(",", "")) == 0:
        number = "0"
    return number + ("%" if unit == "%" else f" {unit}")


def ahead(data, code: str, scenario: str, period: str) -> pd.DataFrame:
    rows = data.ahead[
        (data.ahead.area_code == code) & (data.ahead.scenario == scenario)
        & (data.ahead.period == period)
    ]
    return rows.set_index("measure")


def draw_future(data, pick) -> None:
    code, name = pick.area, data.names[pick.area]
    st.markdown(f"#### The climate ahead in {name}")
    if code not in set(data.ahead.area_code):
        st.info("DMI's Climate Atlas is shown for municipalities and for Denmark as a whole. Pick a municipality under Area.")
        return
    st.markdown("A mortgage runs for 30 years. This is what DMI expects over that time and beyond.")
    left, right = st.columns([3, 2])
    scenario = left.radio(
        "Emissions scenario", list(SCENARIOS), format_func=SCENARIOS.get, index=1,
        horizontal=True, key="scenario", bind="query-params", persist_state="session",
    )
    period = right.radio(
        "When", list(PERIODS), format_func=PERIODS.get, horizontal=True, key="ahead",
        bind="query-params", persist_state="session",
    )
    rows = ahead(data, code, scenario, period)
    outlook = data.ahead[(data.ahead.area_code == code) & (data.ahead.scenario == "reference")]
    before = outlook.set_index("measure").value
    tiles = []
    for measure, (heading, unit, decimals, meaning) in AHEAD.items():
        row = rows.loc[measure]
        notes = [f"Models range from {signed(row.change_low, unit, decimals)} "
                 f"to {signed(row.change_high, unit, decimals)}"]
        if row.change_low < 0 < row.change_high:
            notes[0] += ", so they disagree whether it rises or falls"
        measured = _years(data, code, measure).iloc[-weather.AVERAGED:]
        if measure in ("temperature", "frost_days") and not measured.empty:
            notes.append(f"Measured {measured.index[0]} to {measured.index[-1]}: "
                         f"{measured.mean():.{decimals}f}, against {before[measure]:.{decimals}f} "
                         "in 1981 to 2010")
        tiles.append(
            f'<div class="tile" style="--accent:{theme.ACCENTS["climate"]}">'
            f'<div class="name">{html.escape(heading)}</div>'
            f'<div class="value">{signed(row.change, unit, decimals)}</div>'
            + "".join(f'<div class="note">{html.escape(note)}</div>' for note in notes) +
            f'<div class="note">{html.escape(meaning)}</div></div>'
        )
    st.markdown(f'<div class="tiles">{"".join(tiles)}</div>', unsafe_allow_html=True)
    first, last = period.split("-")
    st.caption(f"Change from the 1981-2010 average to the {first}-{last} average. The range leaves out "
               "the lowest and highest tenth of model results.")

    theme.section("Average temperature, °C", "climate", "device_thermostat")
    colour = theme.colours()
    # Colour, dash and marker together, so the lines differ without colour too.
    lines = {"low": (colour["third"], "dot", "circle"), "medium": (colour["area"], "solid", "square"),
             "high": (colour["violet"], "dash", "diamond")}
    labels = list(ALL_PERIODS)
    temperature = data.ahead[(data.ahead.area_code == code) & (data.ahead.measure == "temperature")]
    reference = temperature[temperature.scenario == "reference"].value.iloc[0]
    figure = go.Figure()
    paths = {}
    for key, (shade, dash, symbol) in lines.items():
        part = temperature[temperature.scenario == key].set_index("period").value
        paths[key] = [reference, *(part[p] for p in ALL_PERIODS[1:])]
        figure.add_scatter(
            x=labels, y=paths[key], name=SCENARIOS[key], mode="lines+markers",
            line={"color": shade, "dash": dash, "width": 3.2 if key == scenario else 1.8},
            marker={"size": 10 if key == scenario else 7, "symbol": symbol},
            hovertemplate="%{y:.1f} °C",
        )
    at = labels.index(period)
    words = (f"With {SCENARIOS[scenario].lower()}, the average temperature in {name} changes from **{reference:.1f} °C** "
             f"(1981 to 2010) to **{paths[scenario][at]:.1f} °C** ({first} to {last}).")
    measured = _years(data, code, "temperature").iloc[-weather.AVERAGED:]
    if not measured.empty and measured.mean() > reference:
        words += (f" Part of that has already happened: DMI measured **{measured.mean():.1f} °C** "
                  f"on average from {measured.index[0]} to {measured.index[-1]}.")
    st.markdown(words)
    # The years chosen above are shaded on the chart.
    figure.add_vrect(x0=at - 0.4, x1=at + 0.4, fillcolor=colour["ink"], opacity=0.08,
                     line_width=0, layer="below")
    theme.plot(figure, 280, table=False, hovermode="x unified", yaxis={"ticksuffix": " °C"},
               xaxis={"type": "category"})
    with st.expander("Show as a table"):
        rows = ["| Years | Low | Medium | Very high |", "|:---|---:|---:|---:|"]
        rows += [f"| {label} | " + " | ".join(f"{paths[k][i]:.1f}" for k in lines) + " |"
                 for i, label in enumerate(labels)]
        st.markdown("\n".join(rows))
    st.caption(
        f"Source: DMI's Klimaatlas, version {VERSION}, retrieved {RETRIEVED} (CC BY 4.0). Low, "
        "medium and very high are the UN climate panel's RCP2.6, RCP4.5 and RCP8.5. These are "
        f"projections for {'all of Denmark' if code == '000' else 'the whole municipality'}, "
        "not for one address."
    )
