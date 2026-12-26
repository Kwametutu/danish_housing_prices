"""How far it is to day care and school, by postcode.

The figures come from ``scripts/build_distances.py``: for every address on the OpenStreetMap
map, the straight-line distance to the nearest day care and the nearest primary or lower
secondary school, summed up by postcode. Day-care sites come from OpenStreetMap and from
Overture Maps (``scripts/fetch_overture.py``), held against Statistics Denmark's count. They are published as ``fact_postcode_distances.csv``.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import i18n
import theme
from i18n import mark, t
from weather import Bad

FACT = "fact_postcode_distances.csv"
KINDS = {"daycare": mark("Day care"), "school": mark("School")}
# What the page says of each kind: (average card, share card, note under the chart).
SAID = {
    "daycare": (mark("Average distance to day care"), mark("Within 1 km of day care"),
                mark("Straight line to the nearest day care.")),
    "school": (mark("Average distance to school"), mark("Within 1 km of school"),
               mark("Straight line to the nearest school.")),
}
NEAR = "within_1km"
KIND_KEY = "distance_kind"
WHOLE = 0.9  # a postcode with less of its residents here reaches into a neighbour
COLUMNS = ["postcode", "area_code", "kind", "addresses", "mean_m", "median_m", "p10_m", "p90_m",
           NEAR, "reliable", "map_date"]
HOLIDAY_HEAVY = 25  # % of dwellings: from here the page says that holiday homes bend the figures
MOST_FAR = 60_000  # metres: above this the map or the join is wrong, not the place


# Day-care sites from the second source (Overture Maps), added to those of OpenStreetMap.
SAME_PLACE_M = 75  # a place this near an OpenStreetMap site is that site
DUPLICATE_M = 40   # two Overture records this near each other are one place
MIN_CONFIDENCE = 0.6
# A place named like a day-care institution is used whatever else its record says.
DAYCARE_WORDS = ("børnehave|bornehave|vuggestue|daginstitution|børnehus|bornehus|børnecenter|"
                 "integreret|dagtilbud|naturbørne|kindergarten|nursery|preschool|børnenes|børneh")
# Childminders, private minding at home, after-school clubs and schools are not day-care
# institutions, and Statistics Denmark's unit count does not include them.
NEVER = r"dagplej|pasningsord|børnepas|bornepas|sfo\b|fritid|skole\b|friskole"
# A place with none of these in its name and a confident record is used too.
UNLIKELY = (NEVER + r"|legestue|gæste|privat|husmoder|dagcenter|ungdom|klub|aktivitet|pleje|"
            r"pension|ældre|plejehjem|senior|akademi|efterskole|højskole|bibliotek|kirke\b|musik|dans|sport|gym|ridning|svøm|lege|tandl")


def extra_sites(osm_xy, found: pd.DataFrame) -> pd.DataFrame:
    """The Overture places to add to the OpenStreetMap day-care sites.

    ``osm_xy`` is an array of the OpenStreetMap sites' positions in metres (n by 2);
    ``found`` has ``name``, ``confidence``, ``status`` and ``x``, ``y`` in the same metres.
    Kept: places not closed and not within ``SAME_PLACE_M`` of an OpenStreetMap site, that
    are named like a day-care institution, or have no name of something else and a record
    of at least ``MIN_CONFIDENCE``, and are not childminders, after-school clubs or schools;
    of any two places within ``DUPLICATE_M`` of each other, the more confident one.
    """
    import numpy as np
    name = found.name.fillna("")
    named = name.str.contains(DAYCARE_WORDS, case=False, regex=True)
    never = name.str.contains(NEVER, case=False, regex=True)
    unlikely = name.str.contains(UNLIKELY, case=False, regex=True)
    sure = ~never & (named | (~unlikely & (found.confidence >= MIN_CONFIDENCE)))
    here = found[sure & (found.status.fillna("open") != "closed")]
    if len(osm_xy) and len(here):
        far = np.ones(len(here), dtype=bool)
        for k, (x, y) in enumerate(zip(here.x.to_numpy(), here.y.to_numpy())):
            far[k] = np.hypot(osm_xy[:, 0] - x, osm_xy[:, 1] - y).min() >= SAME_PLACE_M
        here = here[far]
    here = here.sort_values(["confidence", "name"], ascending=[False, True], kind="stable")
    keep, taken = [], np.empty((0, 2))
    for row in here.itertuples():
        point = np.array([[row.x, row.y]])
        if len(taken) and np.hypot(*(taken - point).T).min() < DUPLICATE_M:
            continue
        keep.append(row.Index)
        taken = np.vstack([taken, point])
    return here.loc[keep].sort_index()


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
    return f"{i18n.number(metres)} m" if metres < 1000 else f"{i18n.number(metres / 1000, 1)} km"


def in_town(data, code: str, kind: str) -> pd.DataFrame:
    """One row per postcode of the municipality, with its labels and its distances."""
    here = data.postcode_areas[data.postcode_areas.area_code == code].set_index("postcode")
    found = data.distances[data.distances.kind == kind].set_index("postcode")
    joined = here[["label", "share", "residents"]].join(found, how="inner")
    # The same gate as the average card: a municipality without a day-care average has no
    # day-care postcodes either, even where a postcode reaches into a better-mapped neighbour.
    if kind == "daycare" and area_profile.value(data, code, "daycare_distance") is None:
        return joined.iloc[0:0]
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
            beside = [f"{area_profile.name_of(data, code)}: {area_profile.text(area_profile.value(data, code, key), 1)} km"
                      for code in (*pick.others, *([area_profile.MEDIAN] if pick.typical else []))]
            note = " · ".join(beside) if beside else t("Straight line, to the nearest")
            if average is None:
                note = t("Too few sites mapped")
            st.metric(t(SAID[kind][0]),
                      "—" if average is None else f"{i18n.number(average, 1)} km", note,
                      delta_color="off", delta_arrow="off", border=True,
                      help=t(context.BY_KEY[key].help))
            share = near(in_town(data, pick.area, kind))
            st.metric(t(SAID[kind][1]),
                      "—" if share is None else i18n.localise(f"{share:,.0f}%"), t("of the addresses"),
                      delta_color="off", delta_arrow="off", border=True,
                      help=t("Share of addresses, counted postcode by postcode and weighted by "
                             "the postcode's residents."))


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
    hover = [t("{addresses:,.0f} addresses<br>nearest tenth: {near}<br>typical (median): {typical}<br>"
               "furthest tenth: {far}<br>average: {average}", addresses=row.addresses, near=read_km(row.p10_m),
               typical=read_km(row.median_m), far=read_km(row.p90_m), average=read_km(row.mean_m))
             for row in found.itertuples()]
    figure.add_trace(go.Scatter(
        x=found.median_m / 1000, y=labels, mode="markers", name=t("Typical address (median)"),
        marker={"color": colour["area"], "size": 14, "line": {"color": colour["line"], "width": 2}},
        cliponaxis=False, customdata=hover, hovertemplate="%{y}<br>%{customdata}<extra></extra>"))
    figure.add_trace(go.Scatter(
        x=found.mean_m / 1000, y=labels, mode="markers", name=t("Average"),
        marker={"color": colour["grey"], "size": 8, "symbol": "diamond",
                "line": {"color": colour["line"], "width": 2}},
        cliponaxis=False, customdata=hover, hovertemplate="%{y}<br>%{customdata}<extra></extra>"))
    theme.plot(figure, 90 + 30 * len(found), table=False, showlegend=True,
               xaxis={"ticksuffix": " km", "range": [0, found.p90_m.max() / 1000 * 1.08],
                      "title": None},
               yaxis={"autorange": "reversed", "ticksuffix": "  "})


def table_of(found: pd.DataFrame) -> pd.DataFrame:
    """The postcodes' distances as numbers, in km, so that a click on a heading sorts them."""
    return pd.DataFrame({
        t("Postcode"): found.label.to_numpy(),
        t("Typical, km"): (found.median_m / 1000).round(2).to_numpy(),
        t("Average, km"): (found.mean_m / 1000).round(2).to_numpy(),
        t("Nearest tenth, km"): (found.p10_m / 1000).round(2).to_numpy(),
        t("Furthest tenth, km"): (found.p90_m / 1000).round(2).to_numpy(),
        t("Within 1 km, %"): found.within_1km.round(0).to_numpy(),
    })


def table(found: pd.DataFrame) -> None:
    frame = table_of(found)
    theme.table(frame, {c: "%.2f" for c in frame.columns[1:5]} | {t("Within 1 km, %"): "%d"},
                height=min(38 + 35 * len(frame), 320))


def draw(data, pick) -> None:
    name = data.names[pick.area]
    theme.section(t("How far to day care and school, by postcode"), "daily", "directions_walk")
    if data.levels[pick.area] != "municipality":
        st.caption(t("Pick a municipality under Area to see its postcodes."))
        return
    cards(data, pick)
    available = {kind: in_town(data, pick.area, kind) for kind in KINDS}
    kinds = [kind for kind, found in available.items() if not found.empty]
    if "daycare" not in kinds:
        st.caption(t(
            "No day-care distance is given for {name}, because the sites we hold cover too few of its "
            "day-care units for the figure to be fair, and it would overstate the distance.", name=name))
    if not kinds:
        return
    kind = i18n.choose(st.pills, t("Show"), kinds, names=KINDS.get, default=kinds[0], required=True,
                       key=KIND_KEY, persist_state="session")
    if kind not in kinds:
        kind = kinds[0]
    found = available[kind]
    chart(found)
    when = i18n.day(pd.Timestamp(found.map_date.iloc[0]).date())
    holiday = area_profile.value(data, pick.area, "holiday_homes")
    notes = [t(SAID[kind][2]) + " " + t("A tenth of a postcode's addresses are nearer than the left end of its "
                                        "line, and a tenth are further than the right end.")]
    if holiday is not None and holiday >= HOLIDAY_HEAVY:
        notes.append(t("Holiday homes are {share:.0f}% of dwellings here, so these distances "
                       "are longer than residents' own.", share=holiday))
    if (found.share < WHOLE).any():
        notes.append(t("* The postcode reaches into a neighbouring municipality."))
    notes.append(t("Source: OpenStreetMap contributors, map of {day}; day care also from Overture Maps Foundation.",
                   day=when))
    st.caption(" ".join(notes))
    with st.expander(t("How these figures are made")):
        st.markdown(t(
            "- Each address on the map is measured to the nearest site, in a straight line. By "
            "road the distance is longer.\n"
            "- The dot is the typical address (the median), the diamond the average.\n"
            "- Addresses include holiday homes and businesses, which the map cannot tell from "
            "homes. A municipality's average counts each postcode as many times as it has "
            "residents.\n"
            "- Sites come from OpenStreetMap and, for day care, also from Overture Maps; neither is "
            "complete. Day care is only given for a municipality where we hold at least three "
            "quarters as many sites as Statistics Denmark counts day-care units; schools are "
            "given everywhere."))
    with st.expander(t("Show as a table")):
        table(found)
        st.caption(t("Nearest tenth: a tenth of the postcode's addresses are this close or closer. Furthest "
                     "tenth: a tenth are this far or further. Within 1 km: the share of its addresses."))
