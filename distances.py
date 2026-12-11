"""How far it is to day care and school, by postcode.

The figures come from ``scripts/build_distances.py``: for every address on the OpenStreetMap
map, the straight-line distance to the nearest day care and the nearest primary or lower
secondary school, summed up by postcode. They are published as ``fact_postcode_distances.csv``.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import theme
from weather import Bad

FACT = "fact_postcode_distances.csv"
KINDS = {"daycare": "Day care", "school": "School"}
NEAR = "within_1km"
WHOLE = 0.9  # a postcode with less of its residents here reaches into a neighbour
COLUMNS = ["postcode", "area_code", "kind", "addresses", "mean_m", "median_m", "p10_m", "p90_m",
           NEAR, "reliable", "map_date"]
HOLIDAY_HEAVY = 25  # % of dwellings: from here the page says that holiday homes bend the figures
MOST_FAR = 60_000  # metres: above this the map or the join is wrong, not the place


def check(frame: pd.DataFrame, postcodes: pd.DataFrame) -> None:
    """The distances are whole, ordered and cover the postcodes the page lists.

    Raises ``Bad``: a table that fails goes nowhere near the published data.
    """
    if list(frame.columns) != COLUMNS:
        raise Bad(f"the distance table has the columns {list(frame.columns)}, not {COLUMNS}")
    if set(frame.kind) != set(KINDS):
        raise Bad(f"the distance table holds the kinds {sorted(set(frame.kind))}")
    if frame.duplicated(["postcode", "kind"]).any():
        raise Bad("the distance table gives a postcode twice for one kind")
    numbers = frame[["addresses", "mean_m", "median_m", "p10_m", "p90_m", NEAR]]
    if numbers.isna().any().any() or (numbers < 0).any().any():
        raise Bad("the distance table has a missing or negative figure")
    if ((frame.p10_m > frame.median_m) | (frame.median_m > frame.p90_m)).any():
        raise Bad("a postcode's tenth percentile, median and ninetieth percentile are out of order")
    if (frame.mean_m > MOST_FAR).any() or (frame[NEAR] > 100).any():
        raise Bad(f"a distance is beyond {MOST_FAR:,} m or a share is above 100%")
    if (frame.addresses < 1).any():
        raise Bad("a postcode has no addresses")
    listed = set(postcodes.postcode)
    missing = listed - set(frame.postcode)
    if len(missing) > 0.02 * len(listed):
        raise Bad(f"{len(missing)} of the {len(listed)} listed postcodes have no distances")
    # A kind that cannot be relied on in most of Denmark is a failed build, not a gap.
    for kind in KINDS:
        share = frame[frame.kind == kind].reliable.mean()
        if share < 0.5:
            raise Bad(f"only {share:.0%} of the postcodes have a reliable {kind} distance")


def summarise(addresses: pd.DataFrame, home: pd.Series, reliable: pd.Series, map_date: str) -> pd.DataFrame:
    """One row per postcode and kind: the spread of the nearest distance over its addresses.

    ``addresses`` has a ``postcode`` and, for each kind, the distance in metres to the nearest
    site. ``home`` names the municipality most of a postcode's addresses are in, and
    ``reliable`` says for each municipality whether its day care is mapped well enough to
    give a figure; a school figure always is.
    """
    rows = []
    for postcode, part in addresses.groupby("postcode"):
        area = home.get(postcode, "")
        for kind in KINDS:
            metres = part[kind].to_numpy()
            rows.append({
                "postcode": postcode, "area_code": area, "kind": kind,
                "addresses": len(metres), "mean_m": round(metres.mean()),
                "median_m": round(float(pd.Series(metres).median())),
                "p10_m": round(float(pd.Series(metres).quantile(0.1))),
                "p90_m": round(float(pd.Series(metres).quantile(0.9))),
                NEAR: round((metres <= 1000).mean() * 100, 1),
                "reliable": bool(kind == "school" or reliable.get(area, False)),
                "map_date": map_date,
            })
    return pd.DataFrame(rows, columns=COLUMNS).sort_values(
        ["postcode", "kind"], ignore_index=True)


def resident_average(postcodes: pd.DataFrame, weights: pd.DataFrame, kind: str) -> pd.Series:
    """A municipality's average distance in km: each postcode's mean counts once per resident.

    Holiday homes are addresses nobody lives at, and in some coastal municipalities they
    outnumber homes; weighting by residents keeps a postcode of summer houses from
    speaking for the people who live there. ``weights`` is the postcode dimension: one row
    per postcode and municipality, with the residents living in that part.
    """
    mean = postcodes[postcodes.kind == kind].set_index("postcode").mean_m
    here = weights[weights.postcode.isin(mean.index)].copy()
    here["total"] = here.postcode.map(mean) * here.residents
    sums = here.groupby("area_code")[["total", "residents"]].sum()
    return sums.total / sums.residents / 1000


def read_km(metres) -> str:
    """A distance as written on the page: metres under a kilometre, otherwise kilometres."""
    if metres is None or pd.isna(metres):
        return "—"
    return f"{metres:,.0f} m" if metres < 1000 else f"{metres / 1000:,.1f} km"


def in_town(data, code: str, kind: str) -> pd.DataFrame:
    """One row per postcode of the municipality, with its labels and its distances."""
    here = data.postcode_areas[data.postcode_areas.area_code == code].set_index("postcode")
    found = data.distances[data.distances.kind == kind].set_index("postcode")
    joined = here[["label", "share", "residents"]].join(found, how="inner")
    return joined[joined.reliable].sort_values("median_m")


def near(found: pd.DataFrame) -> float | None:
    """The share of residents' postcodes' addresses within a kilometre, weighted by residents."""
    if found.empty:
        return None
    return float((found[NEAR] * found.residents).sum() / found.residents.sum())


def cards(data, pick) -> None:
    """The municipality's average resident, for day care and for school."""
    with st.container(key="cards_distances"):
        for kind, key in (("daycare", "daycare_distance"), ("school", "school_distance")):
            average = area_profile.value(data, pick.area, key)
            other = area_profile.value(data, pick.other, key) if pick.other else None
            note = (f"{data.names[pick.other]}: {area_profile.text(other, 1)} km"
                    if pick.other else "Straight line, to the nearest")
            if average is None:
                note = "Too few sites mapped"
            st.metric(f"Average distance to {KINDS[kind].lower()}",
                      "—" if average is None else f"{average:,.1f} km", note,
                      delta_color="off", delta_arrow="off", border=True,
                      help=context.BY_KEY[key].help)
            share = near(in_town(data, pick.area, kind))
            st.metric(f"Within 1 km of {KINDS[kind].lower()}",
                      "—" if share is None else f"{share:,.0f}%", "of the addresses",
                      delta_color="off", delta_arrow="off", border=True,
                      help="Share of addresses, counted postcode by postcode and weighted by "
                           "the postcode's residents.")


def chart(found: pd.DataFrame) -> None:
    """Each postcode as a line from its nearest tenth of addresses to its furthest tenth."""
    colour = theme.colours()
    partly = found.share < WHOLE
    labels = [label + (" *" if outside else "") for label, outside in zip(found.label, partly)]
    figure = go.Figure()
    for label, row in zip(labels, found.itertuples()):
        figure.add_trace(go.Scatter(
            x=[row.p10_m / 1000, row.p90_m / 1000], y=[label, label], mode="lines",
            line={"color": colour["area"], "width": 5}, opacity=0.35, showlegend=False,
            hoverinfo="skip"))
    hover = [f"{row.addresses:,.0f} addresses<br>nearest tenth: {read_km(row.p10_m)}<br>"
             f"typical (median): {read_km(row.median_m)}<br>"
             f"furthest tenth: {read_km(row.p90_m)}<br>average: {read_km(row.mean_m)}"
             for row in found.itertuples()]
    figure.add_trace(go.Scatter(
        x=found.median_m / 1000, y=labels, mode="markers", name="Typical address (median)",
        marker={"color": colour["area"], "size": 14, "line": {"color": colour["line"], "width": 2}},
        cliponaxis=False, customdata=hover, hovertemplate="%{y}<br>%{customdata}<extra></extra>"))
    figure.add_trace(go.Scatter(
        x=found.mean_m / 1000, y=labels, mode="markers", name="Average",
        marker={"color": colour["other"], "size": 8, "symbol": "diamond",
                "line": {"color": colour["line"], "width": 2}},
        cliponaxis=False, customdata=hover, hovertemplate="%{y}<br>%{customdata}<extra></extra>"))
    theme.plot(figure, 90 + 30 * len(found), showlegend=True,
               xaxis={"ticksuffix": " km", "range": [0, found.p90_m.max() / 1000 * 1.08],
                      "title": None},
               yaxis={"autorange": "reversed", "ticksuffix": "  "})


def table(found: pd.DataFrame) -> str:
    """Four columns, so that it fits a phone: the typical address, its range and who is near."""
    rows = ["| Postcode | Typical (average in brackets) | Range | Within 1 km |", "|:---|---:|---:|---:|"]
    rows += [f"| {r.label} | {read_km(r.median_m)} ({read_km(r.mean_m)}) | "
             f"{r.p10_m / 1000:.1f}-{r.p90_m / 1000:.1f} km | {r.within_1km:.0f}% |"
             for r in found.itertuples()]
    return "\n".join(rows)


def draw(data, pick) -> None:
    name = data.names[pick.area]
    theme.section("How far to day care and school, by postcode", "daily", "directions_walk")
    if data.levels[pick.area] != "municipality":
        st.caption("Pick a municipality under Area to see its postcodes.")
        return
    cards(data, pick)
    available = {kind: in_town(data, pick.area, kind) for kind in KINDS}
    kinds = [kind for kind, found in available.items() if not found.empty]
    if "daycare" not in kinds:
        st.caption(
            f"No day-care distance is given for {name}, because the map holds too few of its "
            "day-care units for the figure to be fair, and it would overstate the distance.")
    if not kinds:
        return
    kind = st.pills("Show", kinds, format_func=KINDS.get, default=kinds[0], required=True,
                    key="distance_kind", bind="query-params", persist_state="session")
    if kind not in kinds:
        kind = kinds[0]
    found = available[kind]
    chart(found)
    when = pd.Timestamp(found.map_date.iloc[0]).strftime("%-d %B %Y")
    holiday = area_profile.value(data, pick.area, "holiday_homes")
    notes = [f"Straight line to the nearest {KINDS[kind].lower()}. Each line runs from the nearest "
             "10% of a postcode's addresses to the furthest 10%."]
    if holiday is not None and holiday >= HOLIDAY_HEAVY:
        notes.append(f"Holiday homes are {holiday:.0f}% of dwellings here, so these distances "
                     "are longer than residents' own.")
    if (found.share < WHOLE).any():
        notes.append("* The postcode reaches into a neighbouring municipality.")
    notes.append(f"Source: OpenStreetMap contributors, map of {when}.")
    st.caption(" ".join(notes))
    with st.expander("How these figures are made"):
        st.markdown(
            "- Each address on the map is measured to the nearest site, in a straight line. By "
            "road the distance is longer.\n"
            "- The dot is the typical address (the median), the diamond the average.\n"
            "- Addresses include holiday homes and businesses, which the map cannot tell from "
            "homes. A municipality's average counts each postcode as many times as it has "
            "residents.\n"
            "- The map is not complete. Day care is only given for a municipality where the map "
            "holds at least three quarters as many sites as Statistics Denmark counts day-care "
            "units; schools are given everywhere.")
    with st.expander("Show as a table"):
        st.markdown(table(found))
        st.caption("Range: from the nearest tenth of addresses to the furthest tenth. "
                   "Within 1 km: the share of the postcode's addresses.")
