"""One-page dashboard of Danish housing prices. Reads only the committed files."""

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import housing

BLUE, GREY = "#2a78d6", "#898781"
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

st.set_page_config(page_title="Danish housing prices", page_icon="🏠", layout="centered")

fact, areas, sources = housing.load()
fact["avg_price_dkk_million"] = fact.avg_price_dkk_thousand / 1000
fact["date"] = pd.to_datetime(
    {"year": fact.year, "month": fact.quarter * 3 - 2, "day": 1}
)
names = dict(zip(areas.area_code, areas.area_name))
groups = dict(zip(areas.area_code, areas.area_group))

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
