"""How each measure has moved year by year: the area, the one it is compared with, and Denmark."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import i18n
import theme
from i18n import t

MIN_YEARS = 3
# Measures whose every point pools that year with the two before it (vital.py), so that a small
# municipality's few births, deaths and young people do not swing it.
THREE_YEARS = {"birth_rate", "fertility", "death_rate", "premature_deaths", "neet"}
# A count of people is drawn as an index, so that a town and the whole country share a scale.
INDEXED = {"population"}
SUBJECT, MEASURE = "trend_subject", "trend_measure"
# BOL101 gives the count on 1 January and leaves out two years.
HOME_COUNTS = {"detached_homes", "terraced_homes", "flats", "holiday_homes", "holiday_lived_in",
               "empty_homes"}


def subject_key(domains) -> str:
    return f"{SUBJECT}:{'.'.join(domains)}"


def measure_key(subject: str) -> str:
    return f"{MEASURE}:{subject}"


def series(data, key: str, code: str) -> pd.Series:
    """One measure for one area: the figure by year, years without one left out."""
    if code == area_profile.MEDIAN:
        part = data.history[(data.history.indicator == key) & data.history.area_code.isin(data.towns)]
        return part.groupby("year").value.median().sort_index()
    part = data.history[(data.history.indicator == key) & (data.history.area_code == code)]
    return part.set_index("year").value.sort_index()


def available(data, code: str) -> list:
    """The measures with enough years behind them for this area, in the page's order."""
    counts = data.history[data.history.area_code == code].groupby("indicator").year.nunique()
    return [i for i in context.INDICATORS if counts.get(i.key, 0) >= MIN_YEARS]


change = area_profile.change


def sentence(i, name: str, found: pd.Series, country: pd.Series | None) -> str:
    """Where the area started and ended, and how far Denmark moved over the same years."""
    first, last = int(found.index[0]), int(found.index[-1])
    start = area_profile.text(found.iloc[0], i.decimals)
    end = area_profile.with_unit(area_profile.text(found.iloc[-1], i.decimals), i.unit)
    text = t("**{label}** in {name}: from {start} in {first} to {end} in {last} ({change}).",
             label=t(i.label), name=name, start=start, first=first, end=end, last=last,
             change=change(found.iloc[0], found.iloc[-1], i.unit))
    if country is not None and {first, last} <= set(country.index):
        text += t(" Denmark over the same years: {change}.", change=change(country[first], country[last], i.unit))
    return text


def lines(data, i, pick) -> list[tuple[str, pd.Series, str, str]]:
    """What is drawn: name, figures, colour and line style, the area first."""
    found = []
    for code, name, shade, style in area_profile.compared_lines(data, pick):
        values = series(data, i.key, code)
        if len(values) >= MIN_YEARS:
            found.append((name, values, shade, style))
    return found


def indexed(values: pd.Series) -> pd.Series:
    return values / values.iloc[0] * 100


def chart(i, found) -> None:
    figure = go.Figure()
    index = i.key in INDEXED
    for name, values, shade, style in found:
        drawn = indexed(values) if index else values
        figure.add_trace(go.Scatter(
            x=drawn.index, y=drawn, mode="lines+markers", name=name, connectgaps=False,
            line={"color": shade, "width": 3, "dash": style},
            marker={"size": 7, "color": shade, "line": {"color": theme.colours()["line"], "width": 1.5}},
            hovertemplate=(f"{name}<br>%{{x}}: %{{y:,.{1 if index else i.decimals}~f}}"
                           f"{'' if index else ' ' + t(i.unit)}<extra></extra>")))
    years = sorted({int(y) for _, values, _, _ in found for y in values.index})
    theme.plot(figure, 300, table=False, showlegend=True,
               xaxis={"tickmode": "array", "tickvals": years[::2] if len(years) > 7 else years,
                      "title": None},
               yaxis={"title": None, "tickformat": ",", "ticksuffix": "" if index else (
                   "%" if i.unit.startswith("%") else "")})


def table(i, found) -> None:
    """The chart's figures, newest year first; the figures stay numbers, so a click sorts them."""
    years = sorted({int(y) for _, values, _, _ in found for y in values.index}, reverse=True)
    frame = pd.DataFrame({t("Year"): years})
    for name, values, _, _ in found:
        frame[name] = [area_profile.number_of(values.get(year), i.decimals) for year in years]
    theme.table(frame, {t("Year"): "%d", **{name: "localized" for name, *_ in found}},
                height=min(38 + 35 * len(frame), 320))


@st.fragment
def panel(data, pick) -> None:
    """The measure picker and the chart under it; picking reruns only this panel."""
    listed = available(data, pick.area)
    if not listed:
        st.caption(t("No yearly figures are published for this area."))
        return
    domains = {context.DOMAINS[d]: d for d in dict.fromkeys(i.domain for i in listed)}
    # A widget keeps what the reader last chose while its key stays the same, even when its
    # options change under it; so the key names the options.
    subject = domains[st.pills(t("Subject"), list(domains), key=subject_key(domains.values()),
                               default=next(iter(domains)), required=True, format_func=i18n.held(t))]
    names = {i.label: i.key for i in listed if i.domain == subject}
    key = names[st.selectbox(t("Measure"), list(names), key=measure_key(subject), format_func=i18n.held(t))]
    i = context.BY_KEY[key]
    found = lines(data, i, pick)
    if not found:
        st.caption(t("No yearly figures are published for this area."))
        return
    if found[0][0] == data.names[pick.area]:
        country = next((v for n, v, *_ in found if n == data.names['000']), None)
        if country is None:  # the reader asked for the typical municipality only
            country = series(data, i.key, "000")
        st.markdown(sentence(i, found[0][0], found[0][1], None if pick.area == '000' else country))
    else:
        st.caption(t("No yearly figures are published for {name}; the others are shown.", name=data.names[pick.area]))
    chart(i, found)
    unit = t(i.unit)
    note = (t("Index (2016 = 100), so that a municipality and the country share a scale.") if i.key in INDEXED
            else f"{unit[0].upper()}{unit[1:]}." if unit else "")
    rest = []
    if i.key in {"municipal_tax", "land_tax"}:
        rest.append(t("The latest point is the rate set for the following year."))
    if i.key in {"temperature", "rain", "sunshine", "summer_days", "frost_days"}:
        rest.append(t("Each point is one year; the figure in the profile above averages ten years."))
    if i.key in {"crime", "burglary", "new_homes", "unemployment", "road_injuries", *THREE_YEARS}:
        rest.append(t("Each point is a calendar year (the average of that year and the two before it)."
                      if i.key == "road_injuries" or i.key in THREE_YEARS else "Each point is a calendar year."))
    if i.key == "life_expectancy":
        rest.append(t("Each point covers five years ending in that year, so neighbouring points share four of them: "
                      "read the direction, not one step."))
    if i.key == "women_elected":
        rest.append(t("Municipal elections are held every four years, so each point is one election."))
    if i.key == "immigrants":
        rest.append(t("Counted on 1 January of the next year and set against the residents of the year named."))
    if i.key in HOME_COUNTS:
        rest.append(t("Counted on 1 January; the register has no count for 2021 and 2022."))
    st.caption(" ".join([note, *rest, t("Source: Statistics Denmark; weather from DMI." if i.domain == "climate"
                                        else "Source: Statistics Denmark.")]).strip())
    with st.expander(t("Show as a table")):
        table(i, found)


def draw(data, pick) -> None:
    theme.section(t("How it has changed, year by year"), "money", "show_chart")
    st.caption(t("See how Denmark has changed. Pick a subject and a measure.") if pick.area == "000" else
               t("Compare how {name} and Denmark have changed. Pick a subject and a measure.",
                 name=data.names[pick.area]))
    panel(data, pick)
