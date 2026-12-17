"""Which parts of a municipality cost more: its postcodes over the latest year."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import device
import housing
import i18n
import postcodes
import theme
from i18n import t

WHOLE = 0.9  # a postcode with less of its residents here reaches into a neighbour


def label_room() -> float:
    """How far past the longest bar the axis runs: room for its label ("62,442 (+23%)", about 100 px).

    On a computer 1.5 times leaves it; a phone's plot is about 190 px wide, so the bar must stop
    short of 48% of it, or the label is cut at the edge of the figure.
    """
    return 2.2 if device.phone() else 1.5


def in_town(data, code: str, kind: str) -> pd.DataFrame:
    """The municipality's postcodes that have a price, dearest first."""
    here = data.postcode_areas[data.postcode_areas.area_code == code].set_index("postcode")
    found = here[["label", "share"]].join(postcodes.last_year(data.postcode_prices, kind), how="inner")
    return found.dropna(subset=["price"]).sort_values("price", ascending=False)


def town_year(data, code: str, kind: str) -> float | None:
    """The whole municipality over the same four quarters, worked out the same way."""
    fact = data.m2[(data.m2.property_code == kind) & (data.m2.area_code == code)]
    order = fact.year * 4 + fact.quarter
    newest = (data.m2.year * 4 + data.m2.quarter).max()
    priced = fact[(order > newest - 4)].dropna(subset=["price_per_m2"])
    if priced.empty:
        return None
    weight = priced.sales.astype("float64").fillna(5).clip(lower=5)
    return float((priced.price_per_m2 * weight).sum() / weight.sum())


def span(data) -> str:
    """The four quarters a year's figure covers, such as "2025 Q3 to 2026 Q2"."""
    newest = postcodes.newest(data.postcode_prices)
    quarter = lambda number: i18n.quarter((number - 1) // 4, (number - 1) % 4 + 1)
    return t("{first} to {last}", first=quarter(newest - 3), last=quarter(newest))


def bar_text(price: float, change: float, few: bool) -> str:
    """The words beside a bar, short enough not to run off a phone."""
    if few:
        return f"{i18n.number(price)} †"
    return i18n.number(price) + ("" if pd.isna(change) else f" ({housing.signed(change)})")


def summary(found: pd.DataFrame, name: str) -> str | None:
    """The gap between the dearest and cheapest part, in a sentence.

    Only postcodes with enough sales take part: one sale should not name a winner. And only
    those where at least half the residents live in this municipality: Hellerup is not a
    part of Copenhagen because a corner of it is.
    """
    solid = found[(found.sales >= postcodes.FEW_SALES) & (found.share >= 0.5)]
    if len(solid) < 2:
        return None
    top, bottom = solid.iloc[0], solid.iloc[-1]
    ratio = top.price / bottom.price
    values = {"name": name, "top": top.label, "bottom": bottom.label, "high": top.price, "low": bottom.price}
    if ratio >= 1.5:
        return t("In {name}, a square metre in **{top}** costs {ratio:.1f} times as much as one in "
                 "**{bottom}** (DKK {high:,.0f} against {low:,.0f}).", ratio=ratio, **values)
    return t("In {name}, a square metre in **{top}** costs {gap:.0f}% more than one in "
             "**{bottom}** (DKK {high:,.0f} against {low:,.0f}).", gap=(ratio - 1) * 100, **values)


def table_of(found: pd.DataFrame) -> pd.DataFrame:
    """The chart's figures, dearest first, with the homes sold behind each; numbers, so a click sorts them."""
    return pd.DataFrame({
        t("Postcode"): found.label.to_numpy(),
        t("DKK per m²"): pd.to_numeric(found.price, errors="coerce").round(0).to_numpy(),
        t("1 year, %"): pd.to_numeric(found.change, errors="coerce").round(1).to_numpy(),
        t("Sold"): pd.to_numeric(found.sales, errors="coerce").to_numpy(),
    })


def table(found: pd.DataFrame) -> None:
    frame = table_of(found)
    theme.table(frame, {t("DKK per m²"): "localized", t("1 year, %"): "%+.1f", t("Sold"): "localized"},
                height=min(38 + 35 * len(frame), 320))


def draw(data, pick) -> None:
    name = data.names[pick.area]
    kind = housing.kind_name(pick.kind)
    theme.section(t("Prices by postcode"), "homes", "location_on")
    if data.levels[pick.area] != "municipality":
        st.caption(t("Pick a municipality under Area to compare its postcodes."))
        return
    found = in_town(data, pick.area, pick.kind)
    if found.empty:
        st.caption(t("No postcode in {name} had enough sales of {kind} for a price.", name=name, kind=kind.lower()))
        return
    words = summary(found, name)
    if words:
        st.markdown(words)

    colour = theme.colours()
    few = found.sales < postcodes.FEW_SALES
    partly = found.share < WHOLE
    bars = pd.DataFrame({
        "label": [label + (" *" if outside else "") for label, outside in zip(found.label, partly)],
        "price": found.price.to_numpy(),
        "text": [bar_text(price, c, f) for price, c, f in zip(found.price, found.change, few)],
        "colour": colour["area"],
        "strength": [0.4 if f else 1.0 for f in few],
        "hover": [t("{sold:,.0f} homes sold in the year<br>price published for {quarters:.0f} of 4 quarters",
                    sold=s, quarters=q) for s, q in zip(found.sales, found.quarters)],
    })
    # The whole municipality stands in the ranking as its own grey bar.
    whole = town_year(data, pick.area, pick.kind)
    if whole:
        bars.loc[len(bars)] = ["<b>" + t("All of {name}", name=name) + "</b>", whole,
                               f"<b>{i18n.number(whole)}</b>", colour["grey"], 1.0, t("every postcode together")]
        bars = bars.sort_values("price", ascending=False, ignore_index=True)
    figure = go.Figure(go.Bar(
        x=bars.price, y=bars.label, orientation="h",
        marker={"color": bars.colour.tolist(), "opacity": bars.strength.tolist(), "cornerradius": 4},
        text=bars.text, textposition="outside", cliponaxis=False, customdata=bars.hover,
        hovertemplate=t("%{y}<br>DKK %{x:,.0f} per m²<br>%{customdata}<extra></extra>"),
    ))
    theme.plot(
        figure, 20 + 34 * len(bars), table=False, showlegend=False, bargap=0.28,
        xaxis={"visible": False, "range": [0, bars.price.max() * label_room()]},
        yaxis={"autorange": "reversed", "ticksuffix": "  "},
    )
    notes = [t("DKK per m², {kind}, {span}; the figure in brackets is the change on the year before.",
               kind=kind.lower(), span=span(data))]
    if few.any():
        notes.append(t("† Few sales (faded): fewer than {count} homes sold in the "
                       "year, so treat the price with caution.", count=postcodes.FEW_SALES))
    if partly.any():
        notes.append(t("* The postcode reaches into a neighbouring municipality, and the figure "
                       "covers all of it."))
    if whole:
        notes.append(t("All of {name} is the municipality's own published figure, so it need not "
                       "sit between its postcodes.", name=name))
    notes.append(t("Our yearly average of Finans Danmark's quarterly postcode prices."))
    st.caption(" ".join(notes))
    with st.expander(t("Show as a table, with homes sold")):
        table(found)
