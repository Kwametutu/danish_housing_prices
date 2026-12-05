"""One-page dashboard of Danish housing prices. Reads only the committed files."""

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import housing
import market

BLUE, ORANGE, GREY = "#2a78d6", "#e0662a", "#898781"
MUNICIPAL, INDEX = "Price per m² by municipality", "Official index by area"
RANKINGS = ["Greater Copenhagen", "Sjælland", "All municipalities"]
FD_LICENCE = (
    "It is allowed to copy material from the website free of charge - both "
    "electronically and in paper form - provided that Finance Denmark is expressly "
    "stated as source. It is not allowed to change or distort the content."
)
MEASURES = {
    "Price index (2022 = 100)": ("price_index", "{:.1f}"),
    "Average price (DKK million)": ("avg_price_dkk_million", "{:.2f}"),
}
LICENCE = (
    "All statistics on Statistikbanken.dk and the website dst.dk can be used free of "
    "charge commercially as well as non-commercially. It is, however, required to "
    "indicate the source. This corresponds to the license known as Creative Commons, "
    "CC 4.0 BY"
)


def lines_chart(frame, column, lines, hover, height):
    """Quarterly lines, one per (area code, name, colour, dash); gaps stay gaps."""
    figure = go.Figure()
    for code, name, colour, dash in lines:
        series = frame[frame.area_code == code]
        if series[column].notna().any():
            figure.add_scatter(
                x=series.date,
                y=series[column],
                name=name,
                mode="lines+markers",
                marker={"color": colour, "size": (housing.alone(series[column]) * 5).tolist()},
                line={"color": colour, "width": 2, "dash": dash},
                hovertemplate=hover,
            )
    preliminary = frame[frame.preliminary].date
    figure.add_vrect(
        x0=preliminary.min(),
        x1=preliminary.max(),
        fillcolor=GREY,
        opacity=0.15,
        line_width=0,
    )
    figure.update_layout(
        height=height,
        margin={"l": 0, "r": 0, "t": 10, "b": 0},
        hovermode="x unified",
        showlegend=True,
        legend={"orientation": "h", "yanchor": "top", "y": -0.15, "x": 0},
        xaxis={"fixedrange": True, "hoverformat": "%Y Q%q"},
        yaxis={"fixedrange": True, "rangemode": "tozero"},
    )
    st.plotly_chart(figure, config={"displayModeBar": False})


def municipal_view():
    """Finans Danmark's square metre prices, down to the municipality."""
    fact, areas, released = market.load()
    fact["date"] = pd.to_datetime(
        {"year": fact.year, "month": fact.quarter * 3 - 2, "day": 1}
    )
    names = dict(zip(areas.area_code, areas.area_name))
    groups = dict(zip(areas.area_code, areas.area_group))
    towns = areas[areas.level == "municipality"].sort_values("area_name").area_code
    wider = areas[areas.level != "municipality"].area_code
    codes = [*towns, *wider]

    def label(code):
        if code == "000":
            return names[code]
        return f"{names[code]} · {groups[code]}"

    left, right = st.columns(2)
    area = left.selectbox(
        "Municipality or area",
        codes,
        index=codes.index("101"),
        format_func=label,
        key="muni",
    )
    kind = right.selectbox(
        "Property type",
        list(market.PROPERTY_TYPES),
        format_func=market.PROPERTY_TYPES.get,
        key="muni_property",
    )
    other = st.selectbox(
        "Compare with (optional)",
        [c for c in codes if c not in (area, "000")],
        index=None,
        format_func=label,
        placeholder="Choose a second municipality or area",
        key="muni_compare",
    )
    type_name = market.PROPERTY_TYPES[kind]
    chosen = fact[fact.property_code == kind]
    latest = market.latest(fact, kind).set_index("area_code")
    year, quarter = latest.year.iloc[0], latest.quarter.iloc[0]
    status = " (preliminary)" if latest.preliminary.iloc[0] else ""

    st.markdown(f"**{names[area]}: {type_name.lower()}, {year} Q{quarter}{status}**")
    row = latest.loc[area] if area in latest.index else {}
    change = row.get("change_1y")
    with st.container(horizontal=True):
        st.metric(
            "Price per m², DKK",
            housing.fmt(row.get("price_per_m2"), "{:,.0f}"),
            delta=None if pd.isna(change) else f"{change:+.1f}% in a year",
            border=True,
        )
        st.metric("Homes sold", housing.fmt(row.get("sales"), "{:,.0f}"), border=True)
        st.metric(
            "Days on market",
            housing.fmt(row.get("days_on_market"), "{:,.0f}"),
            border=True,
        )

    lines = [(area, names[area], BLUE, "solid")]
    if other:
        lines.append((other, names[other], ORANGE, "solid"))
    if area != "000":
        lines.append(("000", names["000"], GREY, "dot"))
    early = st.toggle("Show from 1992", key="muni_since")
    shown = chosen if early else chosen[chosen.year >= 2004]
    for code, name, *_ in lines:
        if shown[shown.area_code == code].price_per_m2.isna().all():
            st.info(
                f"Finans Danmark publishes no price per square metre for "
                f"{type_name.lower()} in this area ({name})."
            )
    st.markdown("**Sale price per square metre, DKK, quarterly**")
    lines_chart(shown, "price_per_m2", lines, "%{y:,.0f}", 380)
    st.caption(
        "Shaded: the latest four quarters, which are preliminary. A gap is a quarter "
        "with no published figure."
        + (" Figures before 2004 use another method." if early else "")
    )
    st.markdown(f"**Homes sold per quarter: {names[area]}**")
    lines_chart(
        shown[shown.year >= 2004], "sales", [(area, names[area], BLUE, "solid")], "%{y:,.0f}", 240
    )

    st.subheader("Municipalities compared")
    group = st.radio("Show", RANKINGS, horizontal=True, key="muni_group")
    ranked = latest.reindex(towns)
    if group != "All municipalities":
        ranked = ranked[ranked.index.map(groups) == group]
    ranked = ranked.sort_values("price_per_m2", ascending=False, na_position="last")
    rows = [
        f"{type_name}, {year} Q{quarter}{status}, highest price first.",
        "",
        "| Municipality | DKK/m² | 1\u00a0year | Sold | Days |",
        "|:---|---:|---:|---:|---:|",
    ]
    for code, row in ranked.iterrows():
        cells = [
            names[code],
            housing.fmt(row.price_per_m2, "{:,.0f}"),
            housing.fmt(row.change_1y, "{:+.1f}%"),
            housing.fmt(row.sales, "{:,.0f}"),
            housing.fmt(row.days_on_market, "{:,.0f}"),
        ]
        if code == area:
            cells = [f"**{c}**" for c in cells]
        rows.append("| " + " | ".join(cells) + " |")
    st.markdown("\n".join(rows))
    st.caption(
        "Greater Copenhagen: the municipalities of City of Copenhagen, Copenhagen "
        "environs and North Zealand. Sjælland: the municipalities of Region Zealand, "
        "including Lolland, Falster and Møn. Bornholm is under All municipalities. "
        "— means not published."
    )

    st.subheader("One address")
    st.markdown(
        "These are averages of many sales and say nothing about one home. The tax "
        "authority's public valuation of an address is on "
        "[Vurderingsportalen](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/). "
        "A public valuation is not a sale price."
    )

    st.subheader("Reading the figures")
    st.markdown(
        "- Prices are from completed sales, not asking prices: open-market sales of "
        "homes that were advertised online and appear in the public register.\n"
        "- No price per square metre is published for a municipality with fewer than "
        "five sales in the quarter. A figure resting on few sales can jump.\n"
        "- A price per square metre also moves with which homes were sold.\n"
        "- Figures are recalculated for a year, then final."
    )

    date = dt.date.fromisoformat(released)
    st.divider()
    st.caption(
        "Source: Finans Danmark, Boligmarkedsstatistikken, tables BM010, BM020 and "
        "BM030 ([StatBank](https://rkr.statbank.dk/statbank5a); "
        "[method, in Danish](https://finansdanmark.dk/tal-og-data/boligstatistik/"
        "definitioner-og-metode/metodenotat-boligmarkedsstatistikken/)), released "
        f"{date.day} {date:%B %Y}. Selection, ranking and the 1-year change are our "
        "own.  \n"
        f"Finans Danmark's terms for its website: “{FD_LICENCE}” "
        "([source](https://finansdanmark.dk/en/disclaimer/))."
    )


st.set_page_config(page_title="Danish housing prices", page_icon="🏠", layout="centered")

# Narrow screens: a smaller title and a table that fits without side-scrolling.
st.html(
    "<style>@media (max-width: 640px) {"
    "h1 { font-size: 1.7rem !important; }"
    "[data-testid='stMainBlockContainer'] { padding-top: 3rem; }"
    "[data-testid='stMarkdownContainer'] table { font-size: 0.8rem; width: 100%; }"
    "[data-testid='stMarkdownContainer'] :is(th, td) { padding: 0.25rem 0.35rem; }"
    "}</style>"
)
st.title("Housing prices: Sjælland and Greater Copenhagen")
view = st.radio("View", [MUNICIPAL, INDEX], horizontal=True, key="view")
if view == MUNICIPAL:
    municipal_view()
    st.stop()

fact, areas, sources = housing.load()
fact["avg_price_dkk_million"] = fact.avg_price_dkk_thousand / 1000
fact["date"] = pd.to_datetime(
    {"year": fact.year, "month": fact.quarter * 3 - 2, "day": 1}
)
names = dict(zip(areas.area_code, areas.area_name))
groups = dict(zip(areas.area_code, areas.area_group))


left, right = st.columns(2)
area = left.selectbox(
    "Area",
    list(names),
    index=list(names).index("01"),
    format_func=lambda c: names[c] if c == "000" else f"{names[c]} · {groups[c]}",
    key="area",
)
kind = right.selectbox(
    "Property type",
    list(housing.PROPERTY_TYPES),
    format_func=housing.PROPERTY_TYPES.get,
    key="property",
)
measure = st.radio("Show", list(MEASURES), horizontal=True, key="measure")
column, pattern = MEASURES[measure]
type_name = housing.PROPERTY_TYPES[kind]

chosen = fact[fact.property_code == kind]
figure = go.Figure()
lines = [(area, BLUE, "solid")]
if area != "000":
    lines.append(("000", GREY, "dot"))
for code, colour, dash in lines:
    series = chosen[chosen.area_code == code]
    if series[column].notna().any():
        figure.add_scatter(
            x=series.date,
            y=series[column],
            name=names[code],
            mode="lines+markers",
            marker={"color": colour, "size": (housing.alone(series[column]) * 5).tolist()},
            line={"color": colour, "width": 2, "dash": dash},
            hovertemplate="%{y:" + pattern[2:-1] + "}",
        )
if chosen[chosen.area_code == area][column].isna().all():
    what = "price index" if column == "price_index" else "average price"
    st.info(
        f"Statistics Denmark publishes no {what} for {type_name.lower()} "
        f"in this area ({names[area]})."
    )

preliminary = chosen[chosen.preliminary].date
figure.add_vrect(
    x0=preliminary.min(), x1=preliminary.max(), fillcolor=GREY, opacity=0.15, line_width=0
)
figure.update_layout(
    height=380,
    margin={"l": 0, "r": 0, "t": 10, "b": 0},
    hovermode="x unified",
    showlegend=True,
    legend={"orientation": "h", "yanchor": "top", "y": -0.12, "x": 0},
    xaxis={"fixedrange": True, "hoverformat": "%Y Q%q"},
    yaxis={"fixedrange": True, "rangemode": "tozero"},
)
st.markdown(f"**{type_name}: {measure.lower().replace('dkk', 'DKK')}, quarterly**")
st.plotly_chart(figure, config={"displayModeBar": False})
st.caption("Shaded: the latest four quarters, which are preliminary.")

order = fact.year * 4 + fact.quarter
latest = chosen[order[chosen.index] == order.max()].set_index("area_code")
year, quarter = latest.year.iloc[0], latest.quarter.iloc[0]
status = " (preliminary)" if latest.preliminary.iloc[0] else ""
st.subheader(f"Latest figures: {year} Q{quarter}{status}")
rows = [
    f"{type_name}, by area.",
    "",
    "| Area | Index | 1\u00a0year | DKK\u00a0m | Sales |",
    "|:---|---:|---:|---:|---:|",
]
for code in names:
    row = latest.loc[code] if code in latest.index else {}
    cells = [
        names[code],
        housing.fmt(row.get("price_index"), "{:.1f}"),
        housing.fmt(row.get("yoy_change_pct"), "{:+.1f}%"),
        housing.fmt(row.get("avg_price_dkk_million"), "{:.2f}"),
        housing.fmt(row.get("sales_in_price"), "{:,}"),
    ]
    if code == area:
        cells = [f"**{c}**" for c in cells]
    rows.append("| " + " | ".join(cells) + " |")
st.markdown("\n".join(rows))
st.caption(
    "Index: 2022 = 100. 1 year: change in the index from the same quarter a year "
    "before. DKK m: average price per property sold, in million kroner. Sales: the "
    "number of ordinary free-market sales behind that average. — means not published."
)

st.subheader("What the areas include")
st.markdown(
    "- **Greater Copenhagen** here means City of Copenhagen, Copenhagen environs and "
    "North Zealand. Bornholm is not included. Statistics Denmark publishes no figure "
    "for the three together, so none is shown.\n"
    "- **Sjælland** here means Region Zealand. It includes Lolland, Falster and Møn, "
    "but not Copenhagen or North Zealand.\n"
    "- **Capital Region** is Greater Copenhagen as above plus Bornholm and Christiansø."
)
with st.expander("Municipalities in each area"):
    for row in areas[areas.area_code != "000"].itertuples():
        st.markdown(f"**{row.area_name}:** {row.municipalities}")

st.subheader("Reading the figures")
st.markdown(
    "- Use the **index** to follow how prices have moved. The average price also "
    "moves with which homes happened to be sold, and an average of a few sales says "
    "little.\n"
    "- Statistics Denmark says preliminary average prices are underestimated, and "
    "finds no significant bias in the preliminary index."
)

updated = dt.datetime.fromisoformat(sources["table_updated"]["EJ56"])
st.divider()
st.caption(
    "Source: Statistics Denmark, [StatBank.dk/ej56](https://www.statbank.dk/ej56) "
    "(price index) and [StatBank.dk/ejen77](https://www.statbank.dk/ejen77) (average "
    f"price and sales), as updated {updated.day} {updated:%B %Y}. Selection and "
    "conversion to million kroner are our own.  \n"
    f"Licence, in Statistics Denmark's words: “{LICENCE}” "
    "([source](https://www.dst.dk/en/presse/kildeangivelse))."
)
