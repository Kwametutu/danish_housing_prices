"""Getting around: railway, S-tog, metro and light-rail lines and stations, and how many each municipality has.

The map follows the usual rules of thematic cartography: a quiet base map so the network stands out; the
municipalities shaded by a rate (stations per 100,000 residents), never by a raw count, because a count mostly
shows which municipalities are large; lines in a visual hierarchy with a pale casing so they stay legible where
they cross; a colour for each kind of station, with places to change between kinds ringed; labels only where
there is room for them; and the source and projection stated. The base map is the Web Mercator tiles every web
map uses, drawn with north up.
"""

import html
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import housing
import device
import i18n
import nature
import regions
import theme
from i18n import mark, t

FILE = housing.DATA / "geo" / "transport.json"
# Kind -> (name, light colour, dark colour, line width). Chosen for colour-blind readers in both themes.
MODES = {
    "rail": (mark("Railway"), "#2a6fbb", "#5b95d6", 2.2),
    "stog": (mark("S-tog and local lines, Greater Copenhagen"), "#d6455d", "#e8607a", 2.2),
    "metro": (mark("Metro"), "#7a5ce6", "#9a82f0", 3.4),
    "light": (mark("Light rail and tram"), "#0e93a8", "#27b3a6", 3.0),
}
SHADES = {"rate": mark("Stations per 100,000 residents"), "none": mark("Nothing")}
# The larger towns and cities along the lines: (English, Danish, longitude, latitude). Labelled whatever kinds are shown.
CITIES = [
    ("Copenhagen", "København", 12.5683, 55.6761), ("Aarhus", "Aarhus", 10.2039, 56.1629),
    ("Odense", "Odense", 10.3883, 55.3959), ("Aalborg", "Aalborg", 9.9217, 57.0488),
    ("Esbjerg", "Esbjerg", 8.4521, 55.4765), ("Randers", "Randers", 10.0364, 56.4607),
    ("Kolding", "Kolding", 9.4722, 55.4904), ("Horsens", "Horsens", 9.8503, 55.8607),
    ("Vejle", "Vejle", 9.5357, 55.7113), ("Roskilde", "Roskilde", 12.0803, 55.6415),
    ("Herning", "Herning", 8.9761, 56.1360), ("Silkeborg", "Silkeborg", 9.5451, 56.1697),
    ("Fredericia", "Fredericia", 9.7527, 55.5656), ("Næstved", "Næstved", 11.7609, 55.2299),
    ("Viborg", "Viborg", 9.4020, 56.4532), ("Slagelse", "Slagelse", 11.3544, 55.4028),
    ("Sønderborg", "Sønderborg", 9.7908, 54.9138), ("Frederikshavn", "Frederikshavn", 10.5365, 57.4407),
    ("Hjørring", "Hjørring", 9.9823, 57.4642), ("Holstebro", "Holstebro", 8.6177, 56.3601),
    ("Helsingør", "Helsingør", 12.5914, 56.0361), ("Svendborg", "Svendborg", 10.6089, 55.0598),
    ("Ringsted", "Ringsted", 11.7903, 55.4426), ("Skagen", "Skagen", 10.5878, 57.7209),
    ("Rønne", "Rønne", 14.7106, 55.1037), ("Haderslev", "Haderslev", 9.4894, 55.2494),
    ("Aabenraa", "Aabenraa", 9.4140, 55.0443), ("Thisted", "Thisted", 8.6923, 56.9555),
    ("Hillerød", "Hillerød", 12.3191, 55.9279), ("Kalundborg", "Kalundborg", 11.0912, 55.6797),
]
CITY_KEY = "cities"
WHOLE_COUNTRY = "country"
COUNTRY = (8.0, 54.5, 15.25, 57.8)  # west, south, east, north: Denmark with Bornholm and Skagen
NEAR_STATION = 0.004  # degrees, about 400 m: stations of two shown kinds this close are a place to change
LABEL_LIMIT = 45  # a map of one municipality names every station up to this many


@st.cache_data(show_spinner=False)
def load(version: int) -> dict:
    """The lines and the stations. ``version`` is the file's time stamp, so a new file is read at once."""
    held = json.loads(FILE.read_text(encoding="utf-8"))
    held["stations"] = pd.DataFrame(held["stations"])
    return held


@st.cache_data(show_spinner=False)
def outlines(version: int) -> dict:
    """The municipalities where they really lie (the finder draws Bornholm nearer; a base map cannot)."""
    return json.loads(nature.OUTLINES.read_text(encoding="utf-8"))


def counts(stations: pd.DataFrame, towns: list[str]) -> pd.DataFrame:
    """Stations served by each kind of train in each municipality, the stations themselves and the places to
    change; a municipality without any has zeros.

    The map data hold one row for each kind of train at a station, so København H is three rows (railway,
    S-tog, metro). A station is counted once, by its name within the municipality, and so is a place to change
    (22 Dec 2026: the film showed Copenhagen with 66 stations and 22 places to change; it has 53 and 9).
    """
    table = stations.groupby(["area", "mode"]).size().unstack(fill_value=0).reindex(columns=list(MODES), fill_value=0)
    table = table.reindex(towns, fill_value=0)
    table["stations"] = stations.drop_duplicates(["area", "name"]).groupby("area").size().reindex(towns, fill_value=0)
    table["change"] = (stations[stations.change].drop_duplicates(["area", "name"]).groupby("area").size()
                       .reindex(towns, fill_value=0))
    return table


def rates(counted: pd.DataFrame, residents: pd.Series) -> pd.Series:
    """Stations per 100,000 residents; nothing for a municipality whose residents are not known."""
    return (counted.stations / residents.reindex(counted.index) * 100_000).round(1)


def _frame(geo: dict, code: str | None) -> tuple[dict, float]:
    """Centre and zoom: the chosen municipality, or the whole country with Skagen and Bornholm inside."""
    if code:
        shape = next(f for f in geo["features"] if f["id"] == code)["geometry"]
        return nature.frame_of(shape, height=device.map_height(*device.RAIL_AREA_MAP))
    return nature.fit_view(*COUNTRY, nature.map_width(), device.map_height(*device.RAIL_MAP), margin=0.03)


def places_to_change(stations: pd.DataFrame) -> pd.DataFrame:
    """The stations that lie near a station of another kind, among these stations only."""
    if stations.empty:
        return stations
    xy = stations[["lon", "lat"]].to_numpy()
    kind = stations["mode"].to_numpy()
    near = (np.abs(xy[:, None, 0] - xy[None, :, 0]) < NEAR_STATION) & (np.abs(xy[:, None, 1] - xy[None, :, 1]) < NEAR_STATION)
    return stations[(near & (kind[:, None] != kind[None, :])).any(axis=1)]


def _colour(key: str, dark: bool) -> str:
    return MODES[key][2 if dark else 1]


def _map(data, held: dict, counted: pd.DataFrame, pick, zoomed: bool, shade: str, shown: list[str],
         shown_extras: list[str], base: str = "simple") -> None:
    dark = theme.colours() is theme.DARK
    palette = theme.colours()
    stations = held["stations"]
    stations = stations[stations["mode"].isin(shown)]
    geo = outlines(nature.OUTLINES.stat().st_mtime_ns)
    figure = go.Figure()
    shaded = False

    # 1. The thematic layer: municipalities shaded by a rate, pale, under everything else.
    rate = rates(counted, data.facts["population"])
    known = rate.dropna()
    if shade == "rate" and len(known):
        shaded = True
        ramp = [[i / 5, c] for i, c in enumerate(palette["ramp"])]
        shown = known.clip(upper=known.quantile(0.95))  # a few small municipalities would flatten the scale
        figure.add_trace(go.Choroplethmap(
            geojson=geo, locations=known.index, z=shown, colorscale=ramp,
            marker={"opacity": 0.55, "line": {"width": 0.4, "color": palette["line"]}},
            text=[data.names[c] for c in known.index], customdata=known,
            hovertemplate=t("%{{text}}<br>%{{customdata:.1f}} stations per 100,000 residents<extra></extra>"),
            # the ramp runs to its palest step in dark mode, so the top end is named by what it looks like
            colorbar=theme.legend_bar(t("Stations per 100,000 residents, palest = this or more") if dark else
                                      t("Stations per 100,000 residents, darkest = this or more"), values=shown),
            **theme.scale_range(shown)))

    # 2. Lines: a casing in the background colour first, then the line, widest for the metro.
    casing = "rgba(14,17,23,.9)" if dark else "rgba(255,255,255,.95)"
    for key in MODES:
        if key not in held["lines"] or key not in shown:
            continue
        lon, lat = [], []
        for piece in held["lines"][key]:
            lon += [p[0] for p in piece] + [None]
            lat += [p[1] for p in piece] + [None]
        width = MODES[key][3]
        figure.add_trace(go.Scattermap(lon=lon, lat=lat, mode="lines", line={"width": width + 2.4, "color": casing},
                                       hoverinfo="skip", showlegend=False))
        figure.add_trace(go.Scattermap(lon=lon, lat=lat, mode="lines",
                                       line={"width": width, "color": _colour(key, dark)},
                                       hoverinfo="skip", showlegend=False))

    # 3. Places to change: a ring under the stations, larger than any station.
    change = places_to_change(stations)
    figure.add_trace(go.Scattermap(
        lon=change.lon, lat=change.lat, mode="markers", showlegend=False,
        marker={"size": 17, "color": "#f5c542", "opacity": 0.95}, hoverinfo="skip"))

    # 4. Stations: a pale disc under a coloured dot, so a dot reads on any colour beneath it.
    for key, (name, *_rest) in MODES.items():
        of_kind = stations[stations["mode"] == key]
        if of_kind.empty:
            continue
        figure.add_trace(go.Scattermap(lon=of_kind.lon, lat=of_kind.lat, mode="markers",
                                       marker={"size": 10.5, "color": casing}, hoverinfo="skip", showlegend=False))
        figure.add_trace(go.Scattermap(
            lon=of_kind.lon, lat=of_kind.lat, mode="markers", name=t(name),
            text=of_kind.name, customdata=[data.names.get(a, "") for a in of_kind.area],
            marker={"size": 7.5, "color": _colour(key, dark)},
            hovertemplate=t("%{{text}}<br>{kind}<br>%{{customdata}}<extra></extra>", kind=t(name))))

    # 5. Labels: the places to change on the map of the country; every station on the map of one municipality.
    one = zoomed and pick.area in data.towns
    if one:
        named = stations[stations.area == pick.area]
        if len(named) > LABEL_LIMIT:
            named = change[change.area == pick.area]
        named = named.drop_duplicates("name")
        figure.add_trace(go.Scattermap(
            lon=named.lon, lat=named.lat, mode="text", text=named.name, textposition="top right",
            textfont={"size": 11, "color": palette["ink"]}, hoverinfo="skip", showlegend=False))
    elif CITY_KEY in shown_extras:
        danish = i18n.lang() == "da"
        figure.add_trace(go.Scattermap(  # a ring and a name for each city, over the lines
            lon=[c[2] for c in CITIES], lat=[c[3] for c in CITIES], mode="markers+text",
            text=[c[1] if danish else c[0] for c in CITIES], textposition="top right",
            marker={"size": 6, "color": palette["ink"]}, textfont={"size": 12, "color": palette["ink"]},
            hoverinfo="skip", showlegend=False))

    layers = []
    if one:
        border = nature.outline(pick.area, nature.OUTLINES.stat().st_mtime_ns)
        layers.append({"sourcetype": "geojson", "source": border, "type": "line",
                       "color": "#f1f5f9" if dark else "#0f172a", "line": {"width": 2.2}})
    centre, zoom = _frame(geo, pick.area if one else None)
    view = {"center": centre, "zoom": zoom}
    figure.update_layout(
        map={"style": nature.base_style(base, dark), **view, "layers": layers},
        height=device.map_height(*(device.RAIL_AREA_MAP if one else device.RAIL_MAP)),
        margin=theme.MAP_MARGIN if shaded else {"l": 0, "r": 0, "t": 0, "b": 0}, paper_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    theme.figures(figure)
    theme.describe(t("Map of Denmark's railway, S-tog, metro and light-rail lines and stations, with the "
                     "municipalities shaded by stations per 100,000 residents. The figures are in the table "
                     "below it."))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False, "scrollZoom": True})


def _table(data, counted: pd.DataFrame, rate: pd.Series, pick) -> None:
    frame = counted.assign(rate=rate).sort_values(["stations", "change"], ascending=False)
    order = list(frame.index)
    table = pd.DataFrame({
        t("Municipality"): [data.names[c] for c in order],
        t("Stations"): frame.stations.to_numpy(),
        t("Per 100,000 residents"): frame.rate.to_numpy(),
        t("Railway"): frame["rail"].to_numpy(),
        t("S-tog and local"): frame["stog"].to_numpy(),
        t("Metro"): frame["metro"].to_numpy(),
        t("Light rail and tram"): frame["light"].to_numpy(),
        t("Places to change"): frame.change.to_numpy(),
    })
    formats = {c: "%d" for c in table.columns[1:]}
    formats[t("Per 100,000 residents")] = "%.1f"
    shown = regions.rows(data, order, pick.area)
    theme.table(table.iloc[shown].reset_index(drop=True), formats, shade=regions.shade(order, shown, pick.area),
                bars={t("Stations"): (0, float(frame.stations.max()))}, height=regions.height(shown), fit=True)


def draw(data, pick) -> None:
    held = load(FILE.stat().st_mtime_ns)
    stations = held["stations"]
    counted = counts(stations, data.towns)
    rate = rates(counted, data.facts["population"])
    name = data.names[pick.area]
    st.markdown("#### " + t("Trains, metro and light rail in {name}", name=name))
    one = pick.area in data.towns
    if one:
        mine = counted.loc[pick.area]
        rank = int((counted.stations > mine.stations).sum()) + 1
        theme.section(t("Stations in {name}", name=name), "daily", "train")
        cards = st.columns(5)
        for slot, (label, value) in zip(cards, (
                (t("Stations"), mine.stations), (t(MODES["rail"][0]), mine["rail"]),
                (t("S-tog and local"), mine["stog"]), (t(MODES["metro"][0]), mine["metro"]),
                (t("Light rail and tram"), mine["light"]))):
            slot.metric(label, int(value))
        if mine.stations:
            words = (mark("{name} has **{count}** station. By number of stations it ranks {rank} of the "
                          "{total} municipalities.") if mine.stations == 1 else
                     mark("{name} has **{count}** stations. By number of stations it ranks {rank} of the "
                          "{total} municipalities."))
            st.markdown(t(words, name=name, count=int(mine.stations), rank=rank, total=len(counted)) + " " +
                        t("Stations within about 400 m of a station of another kind, where one can change: "
                          "**{change}**.", change=int(mine.change)))
        else:
            st.info(t("{name} has no railway, metro or light-rail station in the map data. Buses are not "
                      "included, and a station in the next municipality may be close.", name=name))
    else:
        st.info(t("These stations are counted for each municipality. Pick a municipality under Area to see "
                  "its own count."))
    theme.section(t("The network"), "daily", "map")
    left, middle, right = st.columns([5, 3, 5])
    scope = left.segmented_control(
        t("Map area"), [WHOLE_COUNTRY, "area"], default=WHOLE_COUNTRY, required=True, key="transport_scope",
        format_func=lambda k: t("All Denmark") if k == WHOLE_COUNTRY else t("Zoom to {name}", name=name),
    ) if one else WHOLE_COUNTRY
    base = nature.base_choice(middle)
    shade = i18n.choose(right.segmented_control, t("Shade the municipalities by"), list(SHADES),
                        names=SHADES.get, default="rate", required=True, key="transport_shade")
    chosen = st.pills(
        t("Show on the map"), [*MODES, CITY_KEY], selection_mode="multi",
        format_func=i18n.held(lambda k: t(MODES[k][0]) if k in MODES else t("Main cities")),
        default=None if "transport_modes" in st.session_state else [*MODES, CITY_KEY], key="transport_modes",
        persist_state="session")
    kinds = [k for k in MODES if k in (chosen or [])]
    if not kinds:
        st.info(t("Pick at least one kind of transport to draw its lines and stations."))
    key = "".join(f'<span style="--dot:{_colour(k, theme.colours() is theme.DARK)}">{html.escape(t(MODES[k][0]))}</span>'
                  for k in kinds)
    if len(kinds) > 1:
        key += f'<span style="--dot:#f5c542">{html.escape(t("Place to change between kinds"))}</span>'
    if key:
        st.markdown(f'<div class="key">{key}</div>', unsafe_allow_html=True)
    _map(data, held, counted, pick, scope == "area", shade, kinds, [k for k in (chosen or []) if k == CITY_KEY], base)
    theme.section(t("Every municipality"), "daily", "table_rows")
    st.caption(theme.hint(
        mark("Click a column heading to sort. The chosen area is shaded. Gold rings on the map mark "
        "stations within about 400 m of a station of another kind."),
        mark("The chosen area is shaded. Gold rings on the map mark stations within about 400 m of a station of "
        "another kind.")))
    _table(data, counted, rate, pick)
    st.caption(t(
        "Source: OpenStreetMap contributors (ODbL), read on {day}. Heritage railways and yard tracks are left "
        "out. S-tog is told apart from other light rail by its stations in Greater Copenhagen, so the local lines "
        "there are counted with it. Buses and ferries are not included, and a station count says nothing about "
        "how often trains run. Base maps: CARTO (Simple) and OpenFreeMap (Detailed), both from OpenStreetMap data, Web Mercator, north up. The shading is a rate, so that a large "
        "municipality does not look well served only because it has more stations.", day=i18n.day(held["built"])))
