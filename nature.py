"""Climate and nature: flood risk on a map, the weather so far and the climate ahead."""

import json
import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import checklist
import climate
import context
import housing
import i18n
import theme
from i18n import mark, t

LAYERS = housing.DATA / "geo" / "nature"
OUTLINES = housing.DATA / "geo" / "municipalities.geojson"
# key -> (name on the button, fill colour). Checked to stay apart for colour-blind readers.
SHAPES = {
    "sea_flood": (mark("2150 flood zone"), "#2563eb"),
    "natura": (mark("Natura 2000"), "#16a34a"),
    "preserved": (mark("Conservation areas"), "#c2185b"),
}
CHOICES = {**{key: name for key, (name, _) in SHAPES.items()}, "bathing": mark("Bathing spots")}
SHOWN_FIRST = ["sea_flood", "natura", "bathing"]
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
    "**Natura 2000**: the EU's network of areas protecting rare habitats and birds. "
    "**Conservation areas**: land protected by a conservation order, which limits what may "
    "be built there. **Bathing spots**: official sites and their latest water rating."
)


@st.cache_data(show_spinner=False)
def shapes(code: str, version: int) -> list[dict]:
    """What the map of one municipality draws. ``version`` is the file's time stamp."""
    return json.loads((LAYERS / f"{code}.json").read_text(encoding="utf-8"))["features"]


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


def frame_of(geometry: dict, width: int = 320, height: int = 440) -> tuple[dict, float]:
    """Centre and zoom that fit the shape into a map even on a phone."""
    lon, lat = zip(*_points(geometry["coordinates"]))
    centre = {"lon": (min(lon) + max(lon)) / 2, "lat": (min(lat) + max(lat)) / 2}
    tile = 512  # the map library counts zoom in tiles of this many pixels
    across = math.log2(360 * width / (tile * max(max(lon) - min(lon), 0.01)))
    up = math.log2(360 * height * math.cos(math.radians(centre["lat"]))
                   / (tile * max(max(lat) - min(lat), 0.01)))
    return centre, round(min(across, up) - 0.1, 2)


def _map(code: str, chosen: list[str]) -> None:
    found = shapes(code, (LAYERS / f"{code}.json").stat().st_mtime_ns)
    border = outline(code, OUTLINES.stat().st_mtime_ns)
    dark = theme.colours() is theme.DARK
    layers = [
        {"sourcetype": "geojson", "source": {"type": "FeatureCollection", "features": [f]},
         "type": "fill", "color": SHAPES[key][1], "opacity": 0.45}
        for key in SHAPES if key in chosen
        for f in found if f["properties"]["layer"] == key
    ]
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
    centre, zoom = frame_of(border["geometry"])
    figure.update_layout(
        map={"style": "carto-darkmatter" if dark else "carto-positron", "center": centre,
             "zoom": zoom, "layers": layers},
        height=460, margin={"l": 0, "r": 0, "t": 0, "b": 0},
        paper_bgcolor="rgba(0,0,0,0)", showlegend=any(t.showlegend is not False for t in figure.data),
        legend={"orientation": "h", "y": 0.01, "x": 0.01, "title": {"text": t("Bathing water")},
                "bgcolor": "rgba(15,23,42,.75)" if dark else "rgba(255,255,255,.85)"},
    )
    theme.figures(figure)
    theme.describe(t("Map of the chosen municipality with its flood and nature layers. The municipalities are ranked below it."))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False, "scrollZoom": False})


def ranked(data, chosen: str) -> None:
    """Every municipality by the share of its land the sea could flood, as a table that sorts."""
    frame = data.facts.reindex(data.towns).sort_values("sea_flood", ascending=False)
    table = pd.DataFrame({
        t("Rank"): range(1, len(frame) + 1),
        t("Municipality"): [data.names[c] for c in frame.index],
        t("Flood, %"): frame.sea_flood.round(1).to_numpy(),
        t("Natura, %"): frame.natura.round(1).to_numpy(),
        t("Bathing spots"): frame.bathing.round(0).to_numpy(),
    })
    order = list(frame.index)
    theme.table(table, {t("Flood, %"): "%.1f", t("Natura, %"): "%.1f", t("Bathing spots"): "%d"},
                shade={order.index(chosen): "area"} if chosen in order else None, height=38 + 35 * 11)


def draw(data, pick) -> None:
    part = i18n.choose(
        st.segmented_control, t("Show"), list(PARTS), names=PARTS.get, default="land", required=True,
        key="part", persist_state="session", label_visibility="collapsed",
    )
    {"land": land, "weather": climate.draw_weather, "future": climate.draw_future}[part](data, pick)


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
                note = t("{more} of {count} have more", more=more, count=len(data.towns) - 1)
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
                    note = t("{more} of {count} have more", more=more, count=len(data.towns) - 1)
                st.metric(
                    t(indicator.label),
                    area_profile.with_unit(area_profile.text(mine, indicator.decimals), indicator.unit)
                    if mine is not None else "—",
                    note, delta_color="off", delta_arrow="off", border=True, help=t(indicator.help),
                )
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
        _map(code, chosen)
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
