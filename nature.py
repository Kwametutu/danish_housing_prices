"""Climate and nature: flood risk on a map, the weather so far and the climate ahead."""

import html
import json
import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import checklist
import climate
import context
import device
import housing
import i18n
import regions
import theme
from i18n import mark, t

LAYERS = housing.DATA / "geo" / "nature"
OUTLINES = housing.DATA / "geo" / "municipalities.geojson"
# key -> (name on the button, fill colour). Checked to stay apart for colour-blind readers.
GREEN = housing.DATA / "geo" / "green"
GREEN_SHARES = housing.DATA / "reference" / "green_shares.csv"
GREEN_SOURCE = housing.DATA / "reference" / "green_source.json"
# Land cover from OpenStreetMap, drawn as fills.
FILLS = {
    "forest": (mark("Forest"), "#2f7d4f"),
    "heath": (mark("Heath"), "#9b4f96"),
    "lake": (mark("Lakes"), "#1fb5c9"),
    "beach": (mark("Beaches"), "#c98a00"),
    "sea_flood": (mark("2150 flood zone"), "#2a55c7"),
}
# Protected areas, drawn as outlines so that they do not hide what lies under them.
OUTLINED = {
    "natura": (mark("Natura 2000"), "#0f766e"),
    "preserved": (mark("Conservation areas"), "#c2185b"),
}
SHAPES = {**FILLS, **OUTLINED}
CHOICES = {key: SHAPES[key][0] for key in ("forest", "beach", "lake", "heath")} | {
    "bathing": mark("Bathing spots")} | {key: SHAPES[key][0] for key in ("natura", "preserved", "sea_flood")}
SHOWN_FIRST = ["forest", "beach", "lake", "bathing"]
PARTS = {"land": mark("Flood and nature"), "weather": mark("Weather"), "future": mark("Climate ahead")}
# The ratings as the map files hold them, in English.
RATINGS = {mark("Excellent"): "#0369a1", mark("Good"): "#0d9488", mark("Sufficient"): "#d97706",
           mark("Poor"): "#b91c1c", mark("Not yet rated"): "#6b7280"}
CARDS = (("sea_flood", "%"), ("natura", "%"), ("preserved", "%"), ("bathing", ""))
# Land cover, protected nature, air and nitrogen: each in the unit the measure carries.
MORE = ("protected_nature", "sealed_land", "intensive_farmland", "green_per_resident", "no2", "n_deposition")
MEANING = mark(
    "**Flood zone 2150**: land the sea would reach in a storm surge expected once in 100 "
    "years, with the sea level of 2150 if emissions stay high. It is the state's draft map "
    "and counts today's dikes. It leaves out flooding from rain, rivers and groundwater.\n\n"
    "**Forest, heath, lakes and beaches**: land cover read from OpenStreetMap; forest and heath of "
    "3 hectares or more, named lakes of 5 hectares or more, and every mapped beach. "
    "**Natura 2000**: the EU's network of areas protecting rare habitats and birds. "
    "**Conservation areas**: land protected by a conservation order, which limits what may "
    "be built there. **Bathing spots**: official sites and their latest water rating."
)


@st.cache_data(show_spinner=False)
def shapes(code: str, version: int, green_version: int) -> list[dict]:
    """What the map of one municipality draws. The versions are the files' time stamps."""
    found = json.loads((LAYERS / f"{code}.json").read_text(encoding="utf-8"))["features"]
    kept = GREEN / f"{code}.json"
    if kept.exists():
        found += json.loads(kept.read_text(encoding="utf-8"))["features"]
    return found


@st.cache_data(show_spinner=False)
def green_shares(version: int) -> pd.DataFrame:
    """Share of each municipality's land under forest, heath and lakes, and kilometres of beach."""
    return pd.read_csv(GREEN_SHARES, dtype={"area_code": str}).set_index("area_code")


@st.cache_data(show_spinner=False)
def outline(code: str, version: int) -> dict:
    """The municipality's own border, where it really is (the finder moves Bornholm)."""
    found = json.loads(OUTLINES.read_text(encoding="utf-8"))["features"]
    return next(f for f in found if f["id"] == code)


def _points(coordinates):
    if isinstance(coordinates[0], (int, float)):
        yield coordinates
    else:
        for part in coordinates:
            yield from _points(part)


def _mercator(lat: float) -> float:
    """Height of a latitude on a web map, in radians of the world's width."""
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def fit_view(west: float, south: float, east: float, north: float, width: int, height: int,
             margin: float = 0.12) -> tuple[dict, float]:
    """Centre and zoom that put a box inside a map of this size, with a margin all round.

    Web maps are drawn in Web Mercator, so the height of a latitude is not linear; the margin
    is a share of the box on each side, so that a tip or an island at the edge is never cut.
    """
    tile = 512  # the map library counts zoom in tiles of this many pixels
    across = math.log2(360 * width / (tile * max(east - west, 0.01) * (1 + 2 * margin)))
    span = max(_mercator(north) - _mercator(south), 1e-4)
    up = math.log2(2 * math.pi * height / (tile * span * (1 + 2 * margin)))
    middle = (_mercator(north) + _mercator(south)) / 2
    lat = math.degrees(2 * math.atan(math.exp(middle)) - math.pi / 2)
    return {"lon": (west + east) / 2, "lat": lat}, round(min(across, up), 2)


# Base maps, both open data: CARTO's pale map keeps the eye on the layers; OpenFreeMap (OpenStreetMap
# data, free, no key) shows roads, woods, water and place names for finding one's way.
BASES = {"simple": mark("Simple"), "detailed": mark("Detailed")}


def base_style(kind: str | None, dark: bool) -> str:
    """The base map's style: the address of OpenFreeMap's, or the name of CARTO's."""
    if kind == "detailed":
        return "https://tiles.openfreemap.org/styles/" + ("fiord" if dark else "liberty")
    return "carto-darkmatter" if dark else "carto-positron"


def base_choice(where) -> str:
    """The reader's choice of base map, as a control in ``where`` (a page or a column)."""
    return i18n.choose(where.segmented_control, t("Base map"), list(BASES), names=BASES.get, default="simple",
                       required=True, key="base_map", persist_state="session")


def map_width() -> int:
    """About how wide a map will be on this reader's screen: a phone, a tablet or a computer."""
    return device.map_width()


def frame_of(geometry: dict, width: int | None = None, height: int = 600) -> tuple[dict, float]:
    """Centre and zoom that fit the shape into the map with a margin, on the reader's screen."""
    lon, lat = zip(*_points(geometry["coordinates"]))
    return fit_view(min(lon), min(lat), max(lon), max(lat), width or map_width(), height)


def _map(code: str, chosen: list[str], base: str = "simple") -> None:
    kept = GREEN / f"{code}.json"
    found = shapes(code, (LAYERS / f"{code}.json").stat().st_mtime_ns, kept.stat().st_mtime_ns if kept.exists() else 0)
    border = outline(code, OUTLINES.stat().st_mtime_ns)
    dark = theme.colours() is theme.DARK
    layers = []
    for key in SHAPES:  # one layer for each kind, drawn in this order: land cover under the protected outlines
        if key not in chosen:
            continue
        here = [f for f in found if f["properties"]["layer"] == key]
        if not here:
            continue
        source = {"type": "FeatureCollection", "features": here}
        if key in OUTLINED:
            layers.append({"sourcetype": "geojson", "source": source, "type": "line", "color": SHAPES[key][1],
                           "line": {"width": 2.2}})
        else:
            layers.append({"sourcetype": "geojson", "source": source, "type": "fill", "color": SHAPES[key][1],
                           "opacity": 0.6 if key in ("beach", "lake") else 0.5})
    layers.append({"sourcetype": "geojson", "source": border, "type": "line",
                   "color": "#f1f5f9" if dark else "#334155", "line": {"width": 1.6}})
    figure = go.Figure()
    spots = [f for f in found if f["properties"]["layer"] == "bathing"]
    if "bathing" in chosen and spots:
        for rating, colour in RATINGS.items():
            here = [f for f in spots if f["properties"]["rating"] == rating]
            if here:
                figure.add_trace(go.Scattermap(
                    lon=[f["geometry"]["coordinates"][0] for f in here],
                    lat=[f["geometry"]["coordinates"][1] for f in here],
                    mode="markers", name=t(rating), marker={"size": 11, "color": colour},
                    text=[f["properties"]["name"] for f in here],
                    hovertemplate=t("%{{text}}<br>Water: {rating}<extra></extra>", rating=t(rating)),
                ))
    else:  # a map needs one trace, even an empty one
        figure.add_trace(go.Scattermap(lon=[], lat=[], showlegend=False))
    tall = device.map_height(*device.AREA_MAP)
    centre, zoom = frame_of(border["geometry"], height=tall)
    figure.update_layout(
        map={"style": base_style(base, dark), "center": centre,
             "zoom": zoom, "layers": layers},
        height=tall, margin={"l": 0, "r": 0, "t": 0, "b": 0},
        paper_bgcolor="rgba(0,0,0,0)", showlegend=any(t.showlegend is not False for t in figure.data),
        legend={"orientation": "h", "y": 0.01, "x": 0.01, "title": {"text": t("Bathing water")},
                "bgcolor": "rgba(15,23,42,.75)" if dark else "rgba(255,255,255,.85)"},
    )
    theme.figures(figure)
    theme.describe(t("Map of the chosen municipality with its flood and nature layers. The municipalities are ranked below it."))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False, "scrollZoom": True})


def ranked(data, chosen: str) -> None:
    """Every municipality by the share of its land the sea could flood, as a table that sorts."""
    frame = data.facts.reindex(data.towns).sort_values("sea_flood", ascending=False)
    columns = {
        t("Rank"): range(1, len(frame) + 1),
        t("Municipality"): [data.names[c] for c in frame.index],
        t("Flood, %"): frame.sea_flood.round(1).to_numpy(),
        t("Natura, %"): frame.natura.round(1).to_numpy(),
        t("Bathing spots"): frame.bathing.round(0).to_numpy(),
    }
    formats = {t("Flood, %"): "%.1f", t("Natura, %"): "%.1f", t("Bathing spots"): "%d"}
    if GREEN_SHARES.exists():
        green = green_shares(GREEN_SHARES.stat().st_mtime_ns).reindex(frame.index)
        for column, label, form in (("forest", mark("Forest, %"), "%.1f"), ("heath", mark("Heath, %"), "%.1f"),
                                    ("lake", mark("Lakes, %"), "%.1f"), ("beach_km", mark("Beach, km"), "%.1f")):
            columns[t(label)] = green[column].to_numpy()
            formats[t(label)] = form
    table = pd.DataFrame(columns)
    order = list(frame.index)
    shown = regions.rows(data, order, chosen)
    theme.table(table.iloc[shown].reset_index(drop=True), formats,
                shade=regions.shade(order, shown, chosen), height=regions.height(shown))


def shows_weather() -> bool:
    """Whether the weather part is open, before its control is drawn: held by the session, or asked in a link."""
    held = st.session_state.get("part")
    return held == "weather" if held else st.query_params.get("part") == PARTS["weather"]


def draw(data, pick) -> None:
    part = i18n.choose(
        st.segmented_control, t("Show"), list(PARTS), names=PARTS.get, default="land", required=True,
        key="part", persist_state="session", label_visibility="collapsed",
    )
    {"land": land, "weather": climate.draw_weather, "future": climate.draw_future}[part](data, pick)


def have_more(more: int, others: int, draft: bool = False) -> str:
    """How many other municipalities have more of a measure; the state's flood map is a draft, and says so."""
    if more == 0:
        words = (mark("None of the other {count} has more, on the state's draft map") if draft
                 else mark("None of the other {count} has more"))
    elif more == 1:
        words = (mark("One of the other {count} has more, on the state's draft map") if draft
                 else mark("One of the other {count} has more"))
    else:
        words = (mark("{more} of {count} have more, on the state's draft map") if draft
                 else mark("{more} of {count} have more"))
    return t(words, more=more, count=others)


def land(data, pick) -> None:
    code, name = pick.area, data.names[pick.area]
    st.markdown("#### " + t("Nature and flood risk in {name}", name=name))
    one = data.levels[code] == "municipality"
    published = any(area_profile.value(data, code, key) is not None for key, _ in CARDS)
    if not published:
        st.info(t("These land figures are calculated for each municipality, not for {name}. "
                  "Pick a municipality under Area.", name=name))
    with st.container(key="cards_nature"):
        for key, unit in CARDS if published else ():
            indicator = context.BY_KEY[key]
            mine = area_profile.value(data, code, key)
            note = None
            if one and mine is not None:
                more = int((data.facts.reindex(data.towns)[key] > mine).sum())
                note = have_more(more, len(data.towns) - 1)
                if key == "sea_flood":   # the state's map is a draft: the card says so, not only its help text
                    note = have_more(more, len(data.towns) - 1, draft=True)
            st.metric(
                t(indicator.label),
                area_profile.text(mine, indicator.decimals) + (i18n.percent_gap() + unit if mine is not None and unit
                                                                else ""),
                note, delta_color="off", delta_arrow="off", border=True, help=t(indicator.help),
            )
    if published:
        theme.section(t("Land, protected nature and air"), "nature", "landscape")
        with st.container(key="cards_nature_more"):
            for key in MORE:
                indicator = context.BY_KEY[key]
                mine = area_profile.value(data, code, key)
                note = None
                if one and mine is not None:
                    more = int((data.facts.reindex(data.towns)[key] > mine).sum())
                    note = have_more(more, len(data.towns) - 1)
                st.metric(
                    t(indicator.label),
                    area_profile.with_unit(area_profile.text(mine, indicator.decimals), indicator.unit)
                    if mine is not None else "—",
                    note, delta_color="off", delta_arrow="off", border=True, help=t(indicator.help),
                )
    if one and GREEN_SHARES.exists():
        green = green_shares(GREEN_SHARES.stat().st_mtime_ns)
        if code in green.index:
            theme.section(t("Green and blue land in {name}", name=name), "nature", "forest")
            with st.container(key="cards_green"):
                for column, label, unit in (("forest", mark("Forest"), "%"), ("heath", mark("Heath"), "%"),
                                            ("lake", mark("Lakes"), "%"), ("beach_km", mark("Beach"), " km")):
                    mine = float(green.loc[code, column])
                    more = int((green.reindex(data.towns)[column] > mine).sum())
                    st.metric(t(label), i18n.number(mine, 1) + (i18n.percent_gap() + unit if unit == "%" else unit),
                              have_more(more, len(data.towns) - 1),
                              delta_color="off", delta_arrow="off", border=True)
            st.caption(t("Share of the municipality's land, from OpenStreetMap. A forest is counted once, however "
                         "many times it is mapped. Beach is the kilometres of shore."))
    air = area_profile.value(data, code, "pm25")
    if air is not None:
        st.caption(t(
            "Fine particles in the air: {air:.1f} µg/m³ on average in {period}. "
            "This differs little from one municipality to another; a busy street can be much higher.",
            air=air, period=i18n.period(data.periods["pm25"]),
        ))

    if one:
        chosen = st.pills(
            t("Show on the map"), list(CHOICES), selection_mode="multi", format_func=i18n.held(lambda k: t(CHOICES[k])),
            default=None if "layers" in st.session_state else SHOWN_FIRST, key="layers",
            persist_state="session",
        )
        key = "".join(
            f'<span style="--dot:{SHAPES[k][1]}">{html.escape(t(SHAPES[k][0]))}</span>'
            for k in SHAPES if k in chosen and k != "bathing")
        if key:
            st.markdown(f'<div class="key">{key}</div>', unsafe_allow_html=True)
        base = base_choice(st)
        _map(code, chosen, base)
        st.caption(t(MEANING))
    elif published:
        st.info(t("Pick a municipality under Area to see its map."))

    theme.section(t("Check the address itself"), "nature", "search")
    wanted = ("Flood risk", "Noise", "Soil pollution")
    st.markdown("\n".join(
        f"- {t(question)} {', '.join(f'[{t(label)}]({url})' for label, url in tools)}"
        for question, tools in checklist.LOOK_UP if question.startswith(wanted)
    ))
    with st.expander(t("All {count} municipalities, most exposed to the sea first", count=len(data.towns))):
        st.caption(t("Flood %: land a rare storm could flood by 2150 (draft map). Natura %: land "
                     "in Natura 2000 areas. Bathing: spots with excellent water. A dash: not "
                     "published."))
        ranked(data, code)
