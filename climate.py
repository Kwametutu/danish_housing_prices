"""The weather an area has had, from DMI's records, and what DMI expects ahead."""

import datetime as dt
import html
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import housing
import i18n
import theme
import weather
from i18n import mark, t

CARDS = ("temperature", "rain", "sunshine", "frost_days")
UNITS = {"temperature": mark(" °C"), "rain": mark(" mm"), "sunshine": mark(" hours"), "frost_days": mark(" days")}
# How a difference from Denmark is said: (when higher, when lower), one amount and more.
WORDS = {
    "temperature": (mark("{amount} °C warmer than Denmark"), mark("{amount} °C colder than Denmark")),
    "rain": (mark("{amount} mm more than Denmark"), mark("{amount} mm less than Denmark")),
    "sunshine": (mark("{amount} hours more than Denmark"), mark("{amount} hours fewer than Denmark")),
    "frost_days": (mark("{amount} days more than Denmark"), mark("{amount} days fewer than Denmark")),
}
# The same, when the amount is one: "1 day fewer than Denmark".
ONE = {"sunshine": (mark("1 hour more than Denmark"), mark("1 hour fewer than Denmark")),
       "frost_days": (mark("1 day more than Denmark"), mark("1 day fewer than Denmark"))}
# What a card's "?" says when it shows one year rather than the ten-year average.
YEAR_HELP = {
    "temperature": mark("Day and night, all year."),
    "rain": mark("More rain puts more strain on roofs, drains and basements."),
    "sunshine": mark("Hours of bright sunshine."),
    "frost_days": mark("Days when it freezes at some point."),
}
# The years the yearly bars are measured against.
USUAL = (1992, 2020)
SCENARIOS = {"low": mark("Low emissions"), "medium": mark("Medium emissions"), "high": mark("Very high emissions")}
PERIODS = {"2041-2070": mark("Around 2055"), "2071-2100": mark("Around 2085")}
ALL_PERIODS = ("1981-2010", "2011-2040", "2041-2070", "2071-2100")
# measure -> (heading, unit of the change, decimals, what it can mean for a home)
AHEAD = {
    "temperature": (mark("Average temperature"), "°C", 1,
                    mark("Less to pay for heating, warmer rooms in summer.")),
    "rain": (mark("Rain and snow in a year"), "%", 0,
             mark("More water for roofs, gutters and drains to carry away.")),
    "cloudbursts": (mark("Cloudbursts"), "%", 0,
                    mark("Sudden heavy rain can flood basements and low-lying ground. Ask about past floods.")),
    "heatwave_days": (mark("Heatwave days a year"), mark("days"), 1,
                      mark("Top floors and large south-facing windows get hot.")),
    "frost_days": (mark("Days with frost a year"), mark("days"), 0,
                   mark("Less frost wear on pipes, paving and brickwork.")),
}


def _atlas() -> dict:
    """Which Climate Atlas the figures are from, read where scripts/build_outlook.py wrote it.

    Read on every call, not once at import: the host updates a running app in place, and a module
    that is already imported would keep the old version after a rebuild.
    """
    return json.loads((housing.DATA / "reference" / "outlook_source.json").read_text(encoding="utf-8"))


def version() -> str:
    return _atlas()["version"]


def retrieved() -> str:
    """The day the Atlas was last read, as ``11 December 2026``."""
    day = dt.date.fromisoformat(_atlas()["retrieved"])
    return f"{day.day} {day:%B %Y}"


def __getattr__(name: str) -> str:
    """``climate.VERSION`` and ``climate.RETRIEVED`` stay, but come from the file each time."""
    if name == "VERSION":
        return version()
    if name == "RETRIEVED":
        return retrieved()
    raise AttributeError(name)


def usual_difference(years: pd.Series) -> pd.Series:
    """Each year's figure less the average of the usual years."""
    return years - years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()


def _years(data, code: str, measure: str) -> pd.Series:
    rows = data.weather[(data.weather.area_code == code) & (data.weather.measure == measure)]
    return rows.set_index("year").value.sort_index()


def _against_denmark(code: str, key: str, mine: float | None, country: float | None) -> str | None:
    if code == "000" or mine is None or country is None:
        return None
    decimals = context.BY_KEY[key].decimals
    gap = round(mine - country, decimals)
    if not gap:
        return t("same as Denmark")
    return difference(key, gap, decimals)


def difference(key: str, gap: float, decimals: int) -> str:
    """A gap to Denmark in words: "1 day fewer than Denmark"."""
    amount = area_profile.text(abs(gap), area_profile.digits(gap, decimals))
    if amount == "1" and key in ONE:
        return t(ONE[key][gap < 0])
    return t(WORDS[key][gap < 0], amount=amount)


def story(years: pd.Series, name: str) -> str | None:
    """How much warmer the latest ten years were than the same average the bars below use (USUAL)."""
    if len(years) < 2 * weather.AVERAGED:
        return None
    last = years.iloc[-weather.AVERAGED:]
    usual = years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()
    gap = last.mean() - usual
    values = {"start": last.index[0], "end": last.index[-1], "mean": last.mean(), "name": name,
              "gap": abs(gap), "first": USUAL[0], "last": USUAL[1]}
    return t(
        "In {start}-{end}, the average temperature was **{mean:.1f} °C** in {name}, **{gap:.1f} °C warmer** "
        "than the {first}-{last} average." if gap > 0 else
        "In {start}-{end}, the average temperature was **{mean:.1f} °C** in {name}, **{gap:.1f} °C colder** "
        "than the {first}-{last} average.", **values)


def rain_story(years: pd.Series, name: str) -> str:
    """The latest ten years' rain against the usual."""
    usual = years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()
    last = years.iloc[-weather.AVERAGED:]
    gap = (last.mean() / usual - 1) * 100
    values = {"first": last.index[0], "last": last.index[-1], "name": name, "mm": last.mean(), "gap": abs(gap)}
    if abs(gap) < 1:
        return t("From {first} to {last}, {name} had {mm:,.0f} mm of rain and snow a year, about the same as "
                 "the 1992-2020 average.", first=last.index[0], last=last.index[-1], name=name, mm=last.mean())
    return t("From {first} to {last}, {name} had {mm:,.0f} mm of rain and snow a year, **{gap:.0f}% more** "
             "than usual." if gap > 0 else
             "From {first} to {last}, {name} had {mm:,.0f} mm of rain and snow a year, **{gap:.0f}% less** "
             "than usual.", **values)


def year_story(years: pd.Series, year: int, name: str) -> str | None:
    """One year's temperature against the usual."""
    if year not in years.index:
        return None
    gap = years[year] - years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()
    values = {"year": year, "mean": years[year], "name": name, "gap": abs(gap), "first": USUAL[0], "last": USUAL[1]}
    if round(abs(gap), 1) == 0:
        return t("In {year}, the average temperature was **{mean:.1f} °C** in {name}, about the same as the "
                 "{first}-{last} average.", **values)
    return t("In {year}, the average temperature was **{mean:.1f} °C** in {name}, **{gap:.1f} °C warmer** than "
             "the {first}-{last} average." if gap > 0 else
             "In {year}, the average temperature was **{mean:.1f} °C** in {name}, **{gap:.1f} °C colder** than "
             "the {first}-{last} average.", **values)


def rain_year_story(years: pd.Series, year: int, name: str) -> str | None:
    """One year's rain against the usual."""
    if year not in years.index:
        return None
    usual = years[(years.index >= USUAL[0]) & (years.index <= USUAL[1])].mean()
    gap = (years[year] / usual - 1) * 100
    values = {"year": year, "name": name, "mm": years[year], "gap": abs(gap)}
    if abs(gap) < 1:
        return t("In {year}, {name} had {mm:,.0f} mm of rain and snow, about the same as the 1992-2020 average.",
                 **values)
    return t("In {year}, {name} had {mm:,.0f} mm of rain and snow, **{gap:.0f}% more** than usual." if gap > 0 else
             "In {year}, {name} had {mm:,.0f} mm of rain and snow, **{gap:.0f}% less** than usual.", **values)


def shade_year(figure: go.Figure, year: int | None) -> None:
    """Mark the chosen year behind its bar."""
    if year is not None:
        figure.add_vrect(x0=year - 0.5, x1=year + 0.5, fillcolor=theme.colours()["ink"], opacity=0.14,
                         line_width=0, layer="below")


def years_table(temperatures: pd.Series, rain: pd.Series) -> None:
    """The two charts' figures, newest year first; numbers, so a click sorts them."""
    years = sorted(set(temperatures.index) | set(rain.index), reverse=True)
    frame = pd.DataFrame({
        t("Year"): years,
        t("Temperature, °C"): [area_profile.number_of(temperatures.get(y), 1) for y in years],
        t("Rain and snow, mm"): [area_profile.number_of(rain.get(y), 0) for y in years],
    })
    theme.table(frame, {t("Year"): "%d", t("Temperature, °C"): "%.1f", t("Rain and snow, mm"): "%d"},
                height=min(38 + 35 * len(frame), 320))


def draw_weather(data, pick) -> None:
    code, name = pick.area, data.names[pick.area]
    st.markdown("#### " + t("The weather in {name}", name=name))
    temperatures = _years(data, code, "temperature")
    if temperatures.empty:
        st.info(t("DMI publishes weather for municipalities and for Denmark as a whole. Pick a municipality under Area."))
        return
    year = None if pick.period == "latest" else int(pick.period)
    words = story(temperatures, name) if year is None else year_story(temperatures, year, name)
    if words:
        st.markdown(words)
    with st.container(key="cards_weather"):
        for key in CARDS:
            indicator = context.BY_KEY[key]
            if year is None:
                mine, country = (area_profile.value(data, where, key) for where in (code, "000"))
            else:  # a year the measure was not recorded stays a dash
                held = [_years(data, where, key).get(year) for where in (code, "000")]
                mine, country = (None if value is None else float(value) for value in held)
            st.metric(
                t(indicator.label),
                area_profile.text(mine, indicator.decimals) + (t(UNITS[key]) if mine is not None else ""),
                _against_denmark(code, key, mine, country), delta_color="off", delta_arrow="off",
                border=True, help=t(indicator.help if year is None else YEAR_HELP[key]),
            )
    if year is None:
        st.caption(t("Yearly figures, averaged over {period}.",
                     period=i18n.period(data.periods.get("temperature", ""))))
    else:
        st.caption(t("Figures for that year alone, not a ten-year average."))
        first = int(data.weather[data.weather.measure == "sunshine"].year.min())
        if year < first:
            st.caption(t("DMI's sunshine and frost figures start in {first}.", first=first))

    theme.section(t("Yearly temperature compared with the 1992-2020 average"), "climate", "device_thermostat")
    gap = usual_difference(temperatures)
    figure = go.Figure(go.Bar(
        x=gap.index, y=gap,
        marker={"color": ["#d6455d" if g > 0 else "#2f7ed8" for g in gap], "cornerradius": 3},
        customdata=temperatures,
        hovertemplate=t("%{x}: %{customdata:.1~f} °C, %{y:+.1~f} °C from usual<extra></extra>"),
    ))
    shade_year(figure, year)
    theme.plot(figure, 260, table=False, showlegend=False, bargap=0.18,
               yaxis={"ticksuffix": " °C", "tickformat": "+.1~f", "zeroline": True})
    st.caption(t("Red bars are warmer than the {first}-{last} average; blue bars are colder.",
                 first=USUAL[0], last=USUAL[1]))

    rain = _years(data, code, "rain")
    if not rain.empty:
        theme.section(t("Rain and snow each year, mm"), "climate", "rainy")
        words = rain_story(rain, name) if year is None else rain_year_story(rain, year, name)
        if words:
            st.markdown(words)
        colour = theme.colours()
        figure = go.Figure(go.Bar(
            x=rain.index, y=rain, marker={"color": colour["area"], "cornerradius": 3},
            hovertemplate="%{x}: %{y:,.0f} mm<extra></extra>",
        ))
        usual = rain[(rain.index >= USUAL[0]) & (rain.index <= USUAL[1])].mean()
        # No label on the chart: on a phone it covered the early years.
        figure.add_hline(y=usual, line={"color": colour["ink"], "width": 2, "dash": "dot"})
        shade_year(figure, year)
        theme.plot(figure, 230, table=False, showlegend=False, bargap=0.18, yaxis={"tickformat": ",.0f"})
        st.caption(t("Dotted line: the average of {mm:,.0f} mm for {first} to {last}.",
                     mm=usual, first=USUAL[0], last=USUAL[1]))
    with st.expander(t("Show as a table")):
        years_table(temperatures, rain)
    st.caption(t("Source: DMI's climate data (CC BY 4.0); the comparisons are ours."))


def signed(value: float, unit: str, decimals: int) -> str:
    """A change as written on a tile: +1.5 °C, -26 days, +6%."""
    number = f"{value:+,.{area_profile.digits(value, decimals)}f}"
    if float(number.replace(",", "")) == 0:
        number = "0"
    return i18n.localise(number + "%") if unit == "%" else f"{i18n.localise(number)} {t(unit)}"


def ahead(data, code: str, scenario: str, period: str) -> pd.DataFrame:
    rows = data.ahead[
        (data.ahead.area_code == code) & (data.ahead.scenario == scenario)
        & (data.ahead.period == period)
    ]
    return rows.set_index("measure")


def draw_future(data, pick) -> None:
    code, name = pick.area, data.names[pick.area]
    st.markdown("#### " + t("The climate ahead in {name}", name=name))
    if code not in set(data.ahead.area_code):
        st.info(t("DMI's Climate Atlas is shown for municipalities and for Denmark as a whole. "
                  "Pick a municipality under Area."))
        return
    st.markdown(t("A mortgage runs for 30 years. This is what DMI expects over that time and beyond."))
    left, right = st.columns([3, 2])
    scenario = i18n.choose(
        left.radio, t("Emissions scenario"), list(SCENARIOS), names=SCENARIOS.get, index=1,
        horizontal=True, key="scenario", persist_state="session",
    )
    period = i18n.choose(
        right.radio, t("When"), list(PERIODS), names=PERIODS.get, horizontal=True, key="ahead",
        persist_state="session",
    )
    rows = ahead(data, code, scenario, period)
    outlook = data.ahead[(data.ahead.area_code == code) & (data.ahead.scenario == "reference")]
    before = outlook.set_index("measure").value
    tiles = []
    for measure, (heading, unit, decimals, meaning) in AHEAD.items():
        row = rows.loc[measure]
        low, high = signed(row.change_low, unit, decimals), signed(row.change_high, unit, decimals)
        notes = [t("Models range from {low} to {high}, so they disagree on whether it increases or decreases"
                   if row.change_low < 0 < row.change_high else "Models range from {low} to {high}",
                   low=low, high=high)]
        measured = _years(data, code, measure).iloc[-weather.AVERAGED:]
        if measure in ("temperature", "frost_days") and not measured.empty:
            notes.append(t("Measured {first} to {last}: {now}, against {then} in 1981 to 2010",
                           first=measured.index[0], last=measured.index[-1],
                           now=i18n.number(measured.mean(), decimals), then=i18n.number(before[measure], decimals)))
        tiles.append(
            f'<div class="tile" style="--accent:{theme.ACCENTS["climate"]}">'
            f'<div class="name">{html.escape(t(heading))}</div>'
            f'<div class="value">{signed(row.change, unit, decimals)}</div>'
            + "".join(f'<div class="note">{html.escape(note)}</div>' for note in notes) +
            f'<div class="note">{html.escape(t(meaning))}</div></div>'
        )
    st.markdown(f'<div class="tiles">{"".join(tiles)}</div>', unsafe_allow_html=True)
    first, last = period.split("-")
    st.caption(t("Change from the 1981-2010 average to the {first}-{last} average. The range leaves out "
                 "the lowest and highest tenth of model results.", first=first, last=last))

    theme.section(t("Average temperature, °C"), "climate", "device_thermostat")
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
            x=labels, y=paths[key], name=t(SCENARIOS[key]), mode="lines+markers",
            line={"color": shade, "dash": dash, "width": 3.2 if key == scenario else 1.8},
            marker={"size": 10 if key == scenario else 7, "symbol": symbol},
            hovertemplate="%{y:.1~f} °C",
        )
    at = labels.index(period)
    words = t("With {scenario}, the average temperature in {name} changes from **{then:.1f} °C** "
              "(1981 to 2010) to **{later:.1f} °C** ({first} to {last}).",
              scenario=t(SCENARIOS[scenario]).lower(), name=name, then=reference, later=paths[scenario][at],
              first=first, last=last)
    measured = _years(data, code, "temperature").iloc[-weather.AVERAGED:]
    if not measured.empty and measured.mean() > reference:
        reached = measured.mean() >= paths[scenario][at]
        words += t(" That level has already been reached: DMI measured **{mean:.1f} °C** "
                   "on average from {first} to {last}." if reached else
                   " Part of that has already happened: DMI measured **{mean:.1f} °C** "
                   "on average from {first} to {last}.", mean=measured.mean(),
                   first=measured.index[0], last=measured.index[-1])
    st.markdown(words)
    st.caption(t("The tile above gives the median of each model's change. This sentence and the chart give "
                 "the median of the models' temperatures, so the two can differ by up to 0.3 °C."))
    # The years chosen above are shaded on the chart.
    figure.add_vrect(x0=at - 0.4, x1=at + 0.4, fillcolor=colour["ink"], opacity=0.08,
                     line_width=0, layer="below")
    theme.plot(figure, 280, table=False, hovermode="x unified", yaxis={"ticksuffix": " °C"},
               xaxis={"type": "category"})
    with st.expander(t("Show as a table")):
        frame = pd.DataFrame({t("Years"): list(labels), **{
            t(name): [round(float(v), 1) for v in paths[k]] for k, name in zip(lines, (
                mark("Low"), mark("Medium"), mark("Very high")))}})
        theme.table(frame, {c: "%.1f" for c in frame.columns[1:]}, height=min(38 + 35 * len(frame), 320))
    st.caption(t(
        "Source: DMI's Klimaatlas, version {version}, retrieved {day} (CC BY 4.0). Low, "
        "medium and very high are the UN climate panel's RCP2.6, RCP4.5 and RCP8.5. These are "
        "projections for all of Denmark, not for one address." if code == "000" else
        "Source: DMI's Klimaatlas, version {version}, retrieved {day} (CC BY 4.0). Low, "
        "medium and very high are the UN climate panel's RCP2.6, RCP4.5 and RCP8.5. These are "
        "projections for the whole municipality, not for one address.",
        version=version(), day=i18n.day(retrieved()),
    ))
