"""Which parts of a municipality cost more: its postcodes over the latest year."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import housing
import postcodes
import theme

WHOLE = 0.9  # a postcode with less of its residents here reaches into a neighbour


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
    quarter = lambda number: f"{(number - 1) // 4} Q{(number - 1) % 4 + 1}"
    return f"{quarter(newest - 3)} to {quarter(newest)}"


def bar_text(price: float, change: float, few: bool) -> str:
    """The words beside a bar, short enough not to run off a phone."""
    if few:
        return f"{price:,.0f} †"
    return f"{price:,.0f}" + ("" if pd.isna(change) else f" ({housing.signed(change)})")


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
    gap = (f"{ratio:.1f} times as much as" if ratio >= 1.5
           else f"{(ratio - 1) * 100:.0f}% more than")
    return (f"In {name}, a square metre in **{top.label}** costs {gap} one in "
            f"**{bottom.label}** (DKK {top.price:,.0f} against {bottom.price:,.0f}).")


def table(found: pd.DataFrame) -> str:
    """The chart's figures, dearest first, with the homes sold behind each."""
    rows = ["| Postcode | DKK per m² | 1 year | Sold |", "|:---|---:|---:|---:|"]
    rows += [
        f"| {r.label} | {r.price:,.0f} | {'—' if pd.isna(r.change) else housing.signed(r.change)} "
        f"| {'—' if pd.isna(r.sales) else f'{r.sales:,.0f}'} |"
        for r in found.itertuples()
    ]
    return "\n".join(rows)


def draw(data, pick) -> None:
    name = data.names[pick.area]
    kind = housing.PROPERTY_TYPES[pick.kind]
    theme.section("Prices by postcode", "homes", "location_on")
    if data.levels[pick.area] != "municipality":
        st.caption("Pick a municipality under Area to compare its postcodes.")
        return
    found = in_town(data, pick.area, pick.kind)
    if found.empty:
        st.caption(f"No postcode in {name} had enough sales of {kind.lower()} for a price.")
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
        "hover": [f"{s:,.0f} homes sold in the year<br>price published for {q:.0f} of 4 quarters"
                  for s, q in zip(found.sales, found.quarters)],
    })
    # The whole municipality stands in the ranking as its own grey bar.
    whole = town_year(data, pick.area, pick.kind)
    if whole:
        bars.loc[len(bars)] = [f"<b>All of {name}</b>", whole, f"<b>{whole:,.0f}</b>",
                               colour["grey"], 1.0, "every postcode together"]
        bars = bars.sort_values("price", ascending=False, ignore_index=True)
    figure = go.Figure(go.Bar(
        x=bars.price, y=bars.label, orientation="h",
        marker={"color": bars.colour.tolist(), "opacity": bars.strength.tolist(), "cornerradius": 4},
        text=bars.text, textposition="outside", cliponaxis=False, customdata=bars.hover,
        hovertemplate="%{y}<br>DKK %{x:,.0f} per m²<br>%{customdata}<extra></extra>",
    ))
    theme.plot(
        figure, 20 + 34 * len(bars), table=False, showlegend=False, bargap=0.28,
        xaxis={"visible": False, "range": [0, bars.price.max() * 1.5]},
        yaxis={"autorange": "reversed", "ticksuffix": "  "},
    )
    notes = [f"DKK per m², {kind.lower()}, {span(data)}; the figure in brackets is the change "
             "on the year before."]
    if few.any():
        notes.append(f"† Few sales (faded): fewer than {postcodes.FEW_SALES} homes sold in the "
                     "year, so treat the price with caution.")
    if partly.any():
        notes.append("* The postcode reaches into a neighbouring municipality, and the figure "
                     "covers all of it.")
    if whole:
        notes.append(f"All of {name} is the municipality's own published figure, so it need not "
                     "sit between its postcodes.")
    notes.append("Our yearly average of Finans Danmark's quarterly postcode prices.")
    st.caption(" ".join(notes))
    with st.expander("Show as a table, with homes sold"):
        st.markdown(table(found))
