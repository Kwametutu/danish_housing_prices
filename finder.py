"""Find an area: filter the municipalities by what matters to you, on a map and a list."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import housing
import device
import i18n
import market
import theme
import waste
from i18n import mark, t

# key -> (label, decimals, True when the list starts with the highest)
MEASURES = {
    "price": (mark("Price per m², DKK"), 0, False),
    "change": (mark("Price change in a year, %"), 1, True),
    "kind": (mark("Kind of municipality (Statistics Denmark)"), 0, False),
    "income": (mark("Average disposable income, DKK"), 0, True),
    "higher_education": (mark("With higher education, %"), 1, True),
    "unemployment": (mark("Unemployment, %"), 1, False),
    "commute": (mark("Average distance to work, km"), 1, False),
    "crime": (mark("Reported offences per 1,000 residents"), 0, False),
    "burglary": (mark("Home burglaries per 1,000"), 1, False),
    "nature": (mark("Land that is forest, open nature or water, %"), 1, True),
    "land_tax": (mark("Land tax, per 1,000"), 1, False),
    "municipal_tax": (mark("Municipal income tax, %"), 2, False),
    "population_growth": (mark("Population change in five years, %"), 1, True),
    "under_18": (mark("Children under 18, %"), 1, True),
    "kindergarten_ratio": (mark("Children per adult in kindergartens"), 1, False),
    "class_size": (mark("Pupils per school class"), 1, False),
    "population_forecast": (mark("Expected population change in ten years, %"), 1, True),
    "jobs": (mark("Jobs per 100 residents"), 0, True),
    "district_heating": (mark("Homes with district heating, %"), 1, True),
    "new_homes": (mark("New homes per 1,000 residents"), 1, True),
    "gp_distance": (mark("Distance to the nearest doctor, km"), 1, False),
    "daycare_distance": (mark("Distance to the nearest day care, km"), 1, False),
    "school_distance": (mark("Distance to the nearest school, km"), 1, False),
    "road_injuries": (mark("Road injuries and deaths per 1,000 residents"), 2, False),
    "nursing_wait": (mark("Wait for a nursing home, days"), 0, False),
    "sports": (mark("Sports facilities per 10,000"), 0, True),
    "sea_flood": (mark("Land in the 2150 flood zone, %"), 1, False),
    "natura": (mark("Land in Natura 2000 areas, %"), 1, True),
    "bathing": (mark("Bathing spots with excellent water"), 0, True),
    "electric_cars": (mark("Electric cars, % of private cars"), 1, True),
    "broadband": (mark("Homes that can get gigabit internet, %"), 1, True),
    "solar_power": (mark("Solar power, kW per 1,000 residents"), 0, True),
    "wind_power": (mark("Wind turbines on land, kW per 1,000 residents"), 0, False),
    "temperature": (mark("Average temperature, °C"), 1, True),
    "sunshine": (mark("Hours of sunshine a year"), 0, True),
    "rain": (mark("Rain and snow a year, mm"), 0, False),
}
# The chosen measure's column heading, short enough for a phone.
SHORT = {"price": mark("DKK/m²"), "change": mark("1 year"), "kind": mark("Kind"), "income": mark("Income"), "higher_education": mark("Education"),
         "unemployment": mark("Unemployed"), "commute": mark("km"), "crime": mark("Offences"), "burglary": mark("Burglaries"),
         "nature": mark("Nature"), "land_tax": mark("Land tax"), "municipal_tax": mark("Tax"), "population_growth": mark("Growth"),
         "under_18": mark("Children"), "kindergarten_ratio": mark("Per adult"), "class_size": mark("Class"),
         "district_heating": mark("District heat"), "gp_distance": mark("Doctor km"), "daycare_distance": mark("Day care km"),
         "school_distance": mark("School km"),
         "population_forecast": mark("Forecast"), "jobs": mark("Jobs"), "new_homes": mark("New homes"),
         "road_injuries": mark("Injuries"), "nursing_wait": mark("Wait"), "sports": mark("Sports"),
         "sea_flood": mark("Flood %"), "natura": mark("Natura %"), "bathing": mark("Bathing"),
         "electric_cars": mark("Electric %"), "broadband": mark("Gigabit %"), "solar_power": mark("Solar kW"),
         "wind_power": mark("Wind kW"), "temperature": mark("°C"), "sunshine": mark("Sun hours"), "rain": mark("Rain mm")}
# Filter key -> its "no limit" position. A filter left there removes nothing.
NO_LIMIT = {"within": (), "budget": 15.0, "km": 40, "safe": 150, "green": 0, "flood": 75}
DEFAULT_SIZE = 100
# Statistics Denmark's five groups (market.KINDS), from capital to rural: a kind, not an amount, so the map gives each
# its own step of the blue ramp with a legend, and the list names the group instead of drawing a bar.
CATEGORICAL = {"kind"}
KIND_NAMES = waste.GROUP_NAMES


def credit(shade: str) -> str:
    """Who the figures in the list come from."""
    indicator = context.BY_KEY.get(shade)
    if indicator and indicator.table in context.OTHER_SOURCES:
        return t("Prices: Finans Danmark. Other figures: Statistics Denmark; {label}: {source}.",
                 label=label_of(shade), source=t(context.OTHER_SOURCES[indicator.table][0]))
    return t("Prices: Finans Danmark. Other figures: Statistics Denmark.")


def label_of(shade: str) -> str:
    return t(SHORT.get(shade, mark("Value")))


def reset() -> None:
    for key, value in {**NO_LIMIT, "size": DEFAULT_SIZE, "shade": "price"}.items():
        st.session_state[key] = list(value) if isinstance(value, tuple) else value


def _priced(data, kind: str) -> pd.DataFrame:
    """Price, change in a year and, where the newest quarter has none, the quarter an earlier price is from."""
    latest = data.latest[kind]
    frame = pd.DataFrame({"price": latest.price_per_m2, "change": latest.change_1y}).reindex(data.towns)
    frame["price_from"] = None
    newest = latest.iloc[0] if len(latest) else None
    if newest is not None and int(newest.quarter):
        # Where too few sold this quarter for a price, the latest one published in the past year stands in, marked.
        earlier = market.recent(data.m2, kind, int(newest.year), int(newest.quarter)).reindex(data.towns)
        gap = frame.price.isna() & earlier.price_per_m2.notna()
        frame.loc[gap, "price"] = earlier.price_per_m2[gap]
        frame.loc[gap, "price_from"] = [i18n.quarter(int(y), int(q)) for y, q in zip(earlier.year[gap], earlier.quarter[gap])]
    return frame


def table(data, kind: str, size: int) -> pd.DataFrame:
    """One row per municipality with the latest price and every indicator."""
    frame = data.facts.reindex(data.towns).copy()
    if kind == housing.ALL_TYPES:   # the type cheapest per m² in each municipality, each type filled as below
        rows = pd.concat([_priced(data, code).assign(cheapest=code) for code in data.latest])
        rows = rows.sort_values("price", kind="stable", na_position="last")
        priced = rows[~rows.index.duplicated()].reindex(data.towns)
        priced["cheapest"] = priced.cheapest.where(priced.price.notna())
    else:
        priced = _priced(data, kind)
    frame[list(priced.columns)] = priced
    frame["kind"] = pd.to_numeric(pd.Series([data.kinds.get(c, "") for c in frame.index], index=frame.index),
                                  errors="coerce")
    frame["home"] = frame.price * size / 1e6
    frame["name"] = [data.names[c] for c in frame.index]
    keys = {group: key for key, group in housing.GROUPS.items()}
    frame["group"] = [keys.get(data.groups[c], "") for c in frame.index]
    return frame


def matches(frame: pd.DataFrame, within: list[str], budget: float, km: int, safe: int, green: int,
            flood: int = NO_LIMIT["flood"], rank_by: str | None = None):
    """Which municipalities pass, and how many fail only because a figure is missing.

    A municipality with no figure for an active filter is left out: it cannot be shown
    to pass. So is one with no figure for ``rank_by``, the measure the list is ordered by:
    it cannot be given a place, and counting it would make "98 of 98 match" and "number 44 of
    the 98" claim places that do not exist.
    """
    keep = pd.Series(True, index=frame.index)
    unknown = pd.Series(False, index=frame.index)
    if within:  # no region chosen is the whole country
        keep &= frame.group.isin(within)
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
    if rank_by is not None:
        unknown |= keep & frame[rank_by].isna()
        keep &= frame[rank_by].notna()
    return keep, int((unknown & ~keep).sum())


PRICED = ("price", "home")  # the measures read from the price per m²


def _map(data, frame: pd.DataFrame, keep: pd.Series, shade: str, area: str) -> None:
    colour = theme.colours()
    label, decimals, _ = MEASURES[shade]
    label = t(label)
    shown = frame[keep & frame[shade].notna()]
    rest = frame[~frame.index.isin(shown.index)]
    figure = go.Figure()
    if len(rest):
        figure.add_choropleth(
            geojson=data.geo, locations=rest.index, z=[0] * len(rest), showscale=False,
            colorscale=[[0, colour["land"]], [1, colour["land"]]],
            marker={"line": {"color": colour["line"], "width": 0.8}},
            text=rest["name"], hovertemplate=t("%{text}<br>filtered out or no figure<extra></extra>"),
        )
    if len(shown) and shade in CATEGORICAL:
        for code in market.KINDS:
            part = shown[shown[shade] == int(code)]
            if not len(part):
                continue
            step = colour["ramp"][6 - int(code)]  # capital the strongest step, rural the lightest of the five
            figure.add_choropleth(
                geojson=data.geo, locations=part.index, z=[0] * len(part), showscale=False, showlegend=True,
                name=t(KIND_NAMES[code]), colorscale=[[0, step], [1, step]],
                marker={"line": {"color": colour["line"], "width": 0.8}}, text=part["name"],
                hovertemplate="%{text}<br>" + t(KIND_NAMES[code]) + "<extra></extra>",
            )
        figure.update_layout(legend={"orientation": "h", "yanchor": "top", "y": 0, "x": 0, "title": {"text": ""}})
    elif len(shown):
        ramp = [[i / 5, c] for i, c in enumerate(colour["ramp"])]
        figure.add_choropleth(
            geojson=data.geo, locations=shown.index, z=shown[shade], colorscale=ramp,
            marker={"line": {"color": colour["line"], "width": 0.8}},
            colorbar=theme.legend_bar(label, values=shown[shade]), **theme.scale_range(shown[shade]),
            text=shown["name"],
            customdata=[t("<br>from {quarter}", quarter=q) if shade in PRICED and isinstance(q, str) else ""
                        for q in shown["price_from"]],
            hovertemplate="%{text}<br>" + label + ": %{z:,." + str(decimals) + "~f}%{customdata}<extra></extra>",
        )
    if area in frame.index:
        figure.add_choropleth(
            geojson=data.geo, locations=[area], z=[0], showscale=False, hoverinfo="skip",
            colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
            # Thin, and never pale on the dark map, where pale means the top of the scale: 3 px of near-white ink
            # filled Copenhagen and its islets and read as the top price (audit, 22 Dec 2026). Blue is the chosen
            # area's colour; orange is kept for the first compared area.
            marker={"line": {"color": colour["area"] if colour is theme.DARK else colour["ink"], "width": 1.5}},
        )
    figure.update_geos(fitbounds="geojson", visible=False, bgcolor="rgba(0,0,0,0)",
                       projection_type="mercator")
    figure.update_layout(
        height=device.map_height(*device.COUNTRY_MAP), margin=theme.MAP_MARGIN, paper_bgcolor="rgba(0,0,0,0)", dragmode=False,
    )
    theme.figures(figure)
    theme.describe(t("Map of the municipalities that match the filters. The same municipalities are listed below it."))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False, "scrollZoom": False},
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


def _chosen_row() -> None:
    """A click on a row of the list makes that municipality the chosen area."""
    rows = st.session_state.get("found_table", {}).get("selection", {}).get("rows", [])
    codes = st.session_state.get("found_codes", [])
    if rows and rows[0] < len(codes):
        st.session_state["area"] = codes[rows[0]]


def draw(data, pick) -> None:
    kind = housing.kind_name(pick.kind)
    st.markdown("#### " + t("Find the municipalities that suit you"))
    counted = st.empty()  # above the filters, so a phone sees what a filter did
    shade = i18n.choose(
        st.selectbox, t("Colour the map and order the list by"), list(MEASURES),
        names=lambda k: MEASURES[k][0], key="shade", persist_state="session",
    )
    with st.expander(t("Filter: budget, commute, safety, nature"), expanded=True):
        within = i18n.choose(st.pills, t("Where (choose any number; none means everywhere)"), list(housing.GROUPS),
                             names=housing.GROUPS.get, selection_mode="multi", key="within", persist_state="session")
        first_column, second_column, third_column = st.columns(3, gap="medium")
        size = _slider(first_column, t("Size of home, m² ({kind})", kind=kind.lower()), 40, 220, "size", 5)
        budget = _slider(first_column, t("Highest price, DKK million"), 0.5, 15.0, "budget", 0.25,
                         help=t("At 15 there is no limit."), fmt="%g")
        km = _slider(second_column, t("Longest average distance to work, km"), 12, 40, "km", 1,
                     help=t("At 40 there is no limit."))
        safe = _slider(second_column, t("Most reported offences per 1,000 residents"), 35, 150, "safe", 5,
                       help=t("At 150 there is no limit."))
        green = _slider(third_column, t("Least land that is forest, open nature or water, %"), 0, 40, "green", 1)
        flood = _slider(third_column, t("Most land in the 2150 flood zone, %"), 0, 75, "flood", 5,
                        help=t("From the state's draft sea-flood map. At 75 there is no limit."))
        st.button(t("Clear all filters"), on_click=reset)

    frame = table(data, pick.kind, size)
    keep, unknown = matches(frame, within, budget, km, safe, green, flood, rank_by=shade)
    found = int(keep.sum())
    note = t("**{found} of {total} municipalities** match.", found=found, total=len(frame))
    if unknown:
        note += " " + t("{count} left out because a figure is missing; some have too few sales of {kind} to give a price.",
                        count=unknown, kind=kind.lower())
    counted.markdown(note)
    if pick.kind == housing.ALL_TYPES:
        st.caption(t("Price and change are those of the cheapest type of home in each municipality; "
                     "holiday homes count too."))
    # One above the other: the list has too many columns to stand beside the map without cutting figures off.
    where_map, where_list = st.container(), st.container()
    with where_map:
        if not found:
            st.info(t("Nothing matches. Raise the price limit or clear a filter."))
        _map(data, frame, keep, shade, pick.area)
        st.caption(t(
            "Click a municipality to choose it; it then has a blue outline. Grey: left out "
            "by a filter or without a figure. Bornholm is drawn closer to the mainland than it lies."
        ) if theme.colours() is theme.DARK else t(
            "Click a municipality to choose it; it then has a dark outline. Grey: left out "
            "by a filter or without a figure. Bornholm is drawn closer to the mainland than it lies."
        ))
        older = int((keep & frame.price_from.notna()).sum()) if shade in PRICED else 0
        if older:
            words = (mark("One of these prices is from an earlier quarter of the past year, because fewer than five "
                          "{kind} sold there in the latest one; pointing at a municipality shows the quarter.")
                     if older == 1 else
                     mark("{count} of these prices are from an earlier quarter of the past year, because fewer than "
                          "five {kind} sold there in the latest one; pointing at a municipality shows the quarter."))
            st.caption(t(words, count=older, kind=kind.lower()))
    if not found:
        return

    with where_list:
        label, decimals, highest_first = MEASURES[shade]
        listed = frame[keep].sort_values(shade, ascending=not highest_first, na_position="last")
        if pick.area in frame.index and not keep.get(pick.area, False):
            st.caption(t("{name}, the area you chose, does not pass these filters, so it is not in the list.",
                         name=data.names[pick.area]))
        extra = [c for c in ("home", "commute", "crime", "nature") if c != shade]
        heads = {"home": t("Home, DKK m"), "commute": t("To work, km"), "crime": t("Offences"), "nature": t("Nature, %")}
        digits = {"home": 2, "commute": 0, "crime": 0, "nature": 0}
        explained = {
            "home": t("**Home, DKK m**: price of a {size} m² home at the latest price per m²", size=size),
            "commute": t("**To work, km**: average distance to work"),
            "crime": t("**Offences**: reported offences per 1,000 residents a year"),
            "nature": t("**Nature, %**: share of land that is forest, open nature or water"),
        }
        label = t(label)
        heading = (mark("The matches, from capital to rural municipalities") if shade in CATEGORICAL
                   else mark("The matches, highest first") if highest_first else mark("The matches, lowest first"))
        st.markdown("**" + t(heading) + "**")
        st.caption(
            f"**{label_of(shade)}**: {label[0].lower()}{label[1:]}. " + ". ".join(explained[c] for c in extra)
            + ". " + credit(shade)
        )
        st.caption(theme.hint(
            mark("Click a column heading to sort the list; click a row to choose that municipality."),
            mark("The list is in the order set above; choose a municipality in the Area box.")))
        first = label_of(shade)
        columns = {t("Municipality"): listed["name"].to_numpy(), t("Region"): [
            i18n.translated(data.groups[c]) for c in listed.index], first: (
            [t(KIND_NAMES[str(int(k))]) for k in listed[shade]] if shade in CATEGORICAL
            else listed[shade].round(decimals).to_numpy())}
        if pick.kind == housing.ALL_TYPES:
            columns[t("Cheapest type")] = [housing.kind_name(k) if isinstance(k, str) else "—"
                                           for k in listed.cheapest]
        formats = {} if shade in CATEGORICAL else {first: "%.{}f".format(decimals)}
        for c in extra:
            columns[heads[c]] = listed[c].round(digits[c]).to_numpy()
            formats[heads[c]] = "%.{}f".format(digits[c])
        st.session_state["found_codes"] = list(listed.index)
        shade_rows = {list(listed.index).index(pick.area): "area"} if pick.area in listed.index else None
        if pick.area in listed.index and shade in CATEGORICAL:
            st.markdown(t("**{name}** is one of Statistics Denmark's {kind}.", name=data.names[pick.area],
                          kind=t(KIND_NAMES[data.kinds[pick.area]]).lower()))
        elif pick.area in listed.index:
            st.markdown(t("**{name}** is number {rank} of the {count} municipalities in this list.",
                          name=data.names[pick.area], rank=list(listed.index).index(pick.area) + 1, count=len(listed)))
        theme.table(pd.DataFrame(columns), formats, shade=shade_rows, height=38 + 35 * 14,
                    bars=None if shade in CATEGORICAL else {first: (float(listed[shade].min()), float(listed[shade].max()))},
                    select=("found_table", _chosen_row), fit=True)

