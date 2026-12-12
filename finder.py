"""Find an area: filter the municipalities by what matters to you, on a map and a list."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import housing
import theme

# key -> (label, decimals, True when the list starts with the highest)
MEASURES = {
    "price": ("Price per m², DKK", 0, False),
    "change": ("Price change in a year, %", 1, True),
    "income": ("Average disposable income, DKK", 0, True),
    "higher_education": ("With higher education, %", 1, True),
    "unemployment": ("Unemployment, %", 1, False),
    "commute": ("Average distance to work, km", 1, False),
    "crime": ("Reported offences per 1,000 residents", 0, False),
    "burglary": ("Home burglaries per 1,000", 1, False),
    "nature": ("Land that is forest, open nature or water, %", 1, True),
    "land_tax": ("Land tax, per 1,000", 1, False),
    "municipal_tax": ("Municipal income tax, %", 2, False),
    "population_growth": ("Population change in five years, %", 1, True),
    "under_18": ("Children under 18, %", 1, True),
    "kindergarten_ratio": ("Children per adult in kindergartens", 1, False),
    "class_size": ("Pupils per school class", 1, False),
    "population_forecast": ("Expected population change in ten years, %", 1, True),
    "jobs": ("Jobs per 100 residents", 0, True),
    "district_heating": ("Homes with district heating, %", 1, True),
    "new_homes": ("New homes per 1,000 residents", 1, True),
    "gp_distance": ("Distance to the nearest doctor, km", 1, False),
    "daycare_distance": ("Distance to the nearest day care, km", 1, False),
    "school_distance": ("Distance to the nearest school, km", 1, False),
    "road_injuries": ("Road injuries and deaths per 1,000 residents", 2, False),
    "nursing_wait": ("Wait for a nursing home, days", 0, False),
    "sports": ("Sports facilities per 10,000", 0, True),
    "sea_flood": ("Land in the 2150 flood zone, %", 1, False),
    "natura": ("Land in Natura 2000 areas, %", 1, True),
    "bathing": ("Bathing spots with excellent water", 0, True),
    "electric_cars": ("Electric cars, % of private cars", 1, True),
    "broadband": ("Homes that can get gigabit internet, %", 1, True),
    "solar_power": ("Solar power, kW per 1,000 residents", 0, True),
    "wind_power": ("Wind turbines on land, kW per 1,000 residents", 0, False),
    "temperature": ("Average temperature, °C", 1, True),
    "sunshine": ("Hours of sunshine a year", 0, True),
    "rain": ("Rain and snow a year, mm", 0, False),
}
# The chosen measure's column heading, short enough for a phone.
SHORT = {"price": "DKK/m²", "change": "1 year", "income": "Income", "higher_education": "Education",
         "unemployment": "Unemployed", "commute": "km", "crime": "Offences", "burglary": "Burglaries",
         "nature": "Nature", "land_tax": "Land tax", "municipal_tax": "Tax", "population_growth": "Growth",
         "under_18": "Children", "kindergarten_ratio": "Per adult", "class_size": "Class",
         "district_heating": "District heat", "gp_distance": "Doctor km", "daycare_distance": "Day care km",
         "school_distance": "School km",
         "population_forecast": "Forecast", "jobs": "Jobs", "new_homes": "New homes",
         "road_injuries": "Injuries", "nursing_wait": "Wait", "sports": "Sports",
         "sea_flood": "Flood %", "natura": "Natura %", "bathing": "Bathing",
         "electric_cars": "Electric %", "broadband": "Gigabit %", "solar_power": "Solar kW",
         "wind_power": "Wind kW", "temperature": "°C", "sunshine": "Sun hours", "rain": "Rain mm"}
GROUPS = {"all": "Everywhere", **housing.GROUPS}
# Filter key -> its "no limit" position. A filter left there removes nothing.
NO_LIMIT = {"within": "all", "budget": 15.0, "km": 40, "safe": 150, "green": 0, "flood": 75}
DEFAULT_SIZE = 100


def credit(shade: str) -> str:
    """Who the figures in the list come from."""
    words = "Prices: Finans Danmark. Other figures: Statistics Denmark"
    indicator = context.BY_KEY.get(shade)
    if indicator and indicator.table in context.OTHER_SOURCES:
        words += f"; {label_of(shade)}: {context.OTHER_SOURCES[indicator.table][0]}"
    return words + "."


def label_of(shade: str) -> str:
    return SHORT.get(shade, "Value")


def reset() -> None:
    for key, value in {**NO_LIMIT, "size": DEFAULT_SIZE, "shade": "price"}.items():
        st.session_state[key] = value


def table(data, kind: str, size: int) -> pd.DataFrame:
    """One row per municipality with the latest price and every indicator."""
    frame = data.facts.reindex(data.towns).copy()
    latest = data.latest[kind]
    frame["price"] = latest.price_per_m2.reindex(data.towns)
    frame["change"] = latest.change_1y.reindex(data.towns)
    frame["home"] = frame.price * size / 1e6
    frame["name"] = [data.names[c] for c in frame.index]
    keys = {group: key for key, group in housing.GROUPS.items()}
    frame["group"] = [keys.get(data.groups[c], "") for c in frame.index]
    return frame


def matches(frame: pd.DataFrame, within: str, budget: float, km: int, safe: int, green: int,
            flood: int = NO_LIMIT["flood"]):
    """Which municipalities pass, and how many fail only because a figure is missing.

    A municipality with no figure for an active filter is left out: it cannot be shown
    to pass.
    """
    keep = pd.Series(True, index=frame.index)
    unknown = pd.Series(False, index=frame.index)
    if within != NO_LIMIT["within"]:
        keep &= frame.group == within
    for column, limit, free, is_maximum in (
        ("home", budget, NO_LIMIT["budget"], True),
        ("commute", km, NO_LIMIT["km"], True),
        ("crime", safe, NO_LIMIT["safe"], True),
        ("nature", green, NO_LIMIT["green"], False),
        ("sea_flood", flood, NO_LIMIT["flood"], True),
    ):
        if limit == free:
            continue
        passes = frame[column] <= limit if is_maximum else frame[column] >= limit
        unknown |= keep & frame[column].isna()
        keep &= passes.fillna(False)
    return keep, int((unknown & ~keep).sum())


def _map(data, frame: pd.DataFrame, keep: pd.Series, shade: str, area: str) -> None:
    colour = theme.colours()
    label, decimals, _ = MEASURES[shade]
    shown = frame[keep & frame[shade].notna()]
    rest = frame[~frame.index.isin(shown.index)]
    figure = go.Figure()
    if len(rest):
        figure.add_choropleth(
            geojson=data.geo, locations=rest.index, z=[0] * len(rest), showscale=False,
            colorscale=[[0, colour["land"]], [1, colour["land"]]],
            marker={"line": {"color": colour["line"], "width": 0.8}},
            text=rest["name"], hovertemplate="%{text}<br>filtered out or no figure<extra></extra>",
        )
    if len(shown):
        ramp = [[i / 5, c] for i, c in enumerate(colour["ramp"])]
        figure.add_choropleth(
            geojson=data.geo, locations=shown.index, z=shown[shade], colorscale=ramp,
            marker={"line": {"color": colour["line"], "width": 0.8}},
            colorbar=theme.legend_bar(label),
            text=shown["name"],
            hovertemplate="%{text}<br>" + label + ": %{z:,." + str(decimals) + "~f}<extra></extra>",
        )
    if area in frame.index:
        figure.add_choropleth(
            geojson=data.geo, locations=[area], z=[0], showscale=False, hoverinfo="skip",
            colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
            marker={"line": {"color": colour["ink"], "width": 3}},
        )
    figure.update_geos(fitbounds="geojson", visible=False, bgcolor="rgba(0,0,0,0)",
                       projection_type="mercator")
    figure.update_layout(
        height=460, margin=theme.MAP_MARGIN, paper_bgcolor="rgba(0,0,0,0)", dragmode=False,
    )
    theme.describe("Map of the municipalities that match the filters. The same municipalities are listed below it.")
    st.plotly_chart(figure, config={"displayModeBar": False, "scrollZoom": False},
                    key="map", on_select=_picked, selection_mode="points")


def _picked() -> None:
    """A click on the map makes that municipality the chosen area."""
    points = st.session_state.get("map", {}).get("selection", {}).get("points", [])
    if points and points[0].get("location"):
        st.session_state["area"] = points[0]["location"]


def _slider(column, label, low, high, key, step, help=None, fmt=None):
    default = {**NO_LIMIT, "size": DEFAULT_SIZE}[key]
    if key not in st.session_state and key not in st.query_params:
        st.session_state[key] = default
    return column.slider(label, low, high, key=key, step=step, help=help, format=fmt,
                         bind="query-params", persist_state="session")


def draw(data, pick) -> None:
    kind = housing.PROPERTY_TYPES[pick.kind]
    st.markdown("#### Find the municipalities that suit you")
    controls, results = st.columns([5, 7], gap="medium")
    with controls:
        counted = st.empty()  # above the filters, so a phone sees what a filter did
        shade = st.selectbox(
            "Colour the map and order the list by", list(MEASURES),
            format_func=lambda k: MEASURES[k][0], key="shade", bind="query-params",
            persist_state="session",
        )
        with st.expander("Filter: budget, commute, safety, nature", expanded=True):
            within = st.radio("Where", list(GROUPS), format_func=GROUPS.get, horizontal=True,
                              key="within", bind="query-params", persist_state="session")
            size = _slider(st, f"Size of home, m² ({kind.lower()})", 40, 220, "size", 5)
            budget = _slider(st, "Highest price, DKK million", 0.5, 15.0, "budget", 0.25,
                             help="At 15 there is no limit.", fmt="%g")
            km = _slider(st, "Longest average distance to work, km", 12, 40, "km", 1,
                         help="At 40 there is no limit.")
            safe = _slider(st, "Most reported offences per 1,000 residents", 35, 150, "safe", 5,
                           help="At 150 there is no limit.")
            green = _slider(st, "Least land that is forest, open nature or water, %", 0, 40, "green", 1)
            flood = _slider(st, "Most land in the 2150 flood zone, %", 0, 75, "flood", 5,
                            help="From the state's draft sea-flood map. At 75 there is no limit.")
            st.button("Clear all filters", on_click=reset)

    frame = table(data, pick.kind, size)
    keep, unknown = matches(frame, within, budget, km, safe, green, flood)
    found = int(keep.sum())
    note = f"**{found} of {len(frame)} municipalities** match."
    if unknown:
        note += f" {unknown} left out because a figure is missing."
    counted.markdown(note)
    with results:
        if not found:
            st.info("Nothing matches. Raise the price limit or clear a filter.")
        _map(data, frame, keep, shade, pick.area)
        st.caption(
            "Click a municipality to choose it; it then has a dark outline. Grey: left out "
            "by a filter or without a figure. Bornholm is drawn closer to the mainland than it lies."
        )
    if not found:
        return

    label, decimals, highest_first = MEASURES[shade]
    listed = frame[keep].sort_values(shade, ascending=not highest_first, na_position="last")
    if pick.area in frame.index and not keep.get(pick.area, False):
        st.caption(f"{data.names[pick.area]}, the area you chose, does not pass these filters, "
                   "so it is not in the list.")
    extra = [c for c in ("home", "commute", "crime", "nature") if c != shade]
    heads = {"home": "Home", "commute": "km", "crime": "Offences", "nature": "Nature"}
    digits = {"home": 2, "commute": 0, "crime": 0, "nature": 0}
    cell = lambda v, d: area_profile.text(v, d)
    rows = ["| Municipality | " + SHORT.get(shade, "Value") + " | " + " | ".join(heads[c] for c in extra) + " |",
            "|:---|---:|" + "---:|" * len(extra)]
    for code, row in listed.iterrows():
        name = f"**{row['name']}** :blue[●]" if code == pick.area else row["name"]
        rows.append("| " + " | ".join(
            [name, cell(row[shade], decimals), *(cell(row[c], digits[c]) for c in extra)]) + " |")
    explained = {
        "home": f"**Home**: price of a {size} m² home at the latest price per m², DKK million",
        "commute": "**km**: average distance to work",
        "crime": "**Offences**: reported offences per 1,000 residents a year",
        "nature": "**Nature**: % of land that is forest, open nature or water",
    }
    st.markdown(f"**The matches, {'highest' if highest_first else 'lowest'} first**")
    st.caption(
        f"**{SHORT.get(shade, 'Value')}**: {label[0].lower()}{label[1:]}. " + ". ".join(explained[c] for c in extra)
        + ". " + credit(shade)
    )
    st.markdown("\n".join(rows))
