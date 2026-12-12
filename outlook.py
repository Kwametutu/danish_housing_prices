"""The economy a buyer faces: mortgage rates, inflation, and house prices after inflation."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import housing
import theme


def series(economy: pd.DataFrame, name: str) -> pd.Series:
    """One national series by month, oldest first."""
    part = economy[economy.series == name].sort_values("month")
    return pd.Series(part.value.to_numpy(), index=pd.to_datetime(part.month + "-01"))


def change_in_a_year(values: pd.Series):
    before = values.get(values.index[-1] - pd.DateOffset(years=1))
    return None if before is None else float(values.iloc[-1] - before)


def real_prices(data, kind: str) -> pd.DataFrame:
    """The national price per m² as paid, and in the money of the latest quarter."""
    fact = data.m2[(data.m2.area_code == "000") & (data.m2.property_code == kind)]
    fact = fact[fact.price_per_m2.notna()].sort_values("date")
    cpi = series(data.economy, "consumer_prices")
    # The middle month of each quarter stands for the quarter.
    then = cpi.reindex(fact.date + pd.DateOffset(months=1)).to_numpy()
    frame = pd.DataFrame({"date": fact.date.to_numpy(), "paid": fact.price_per_m2.to_numpy(), "cpi": then})
    frame = frame.dropna()
    frame["today"] = frame.paid * frame.cpi.iloc[-1] / frame.cpi
    return frame


def _line(figure, values: pd.Series, name: str, colour: str, dash="solid", unit="%") -> None:
    figure.add_scatter(x=values.index, y=values, name=name, mode="lines",
                       line={"color": colour, "width": 2.4, "dash": dash},
                       hovertemplate="%{y:.2f}" + unit)


def draw(data, pick) -> None:
    colour = theme.colours()
    economy = data.economy
    st.markdown("#### Interest rates, inflation and what they mean for prices")
    shown = (
        ("mortgage_average", "Average rate on new mortgage loans"),
        ("mortgage_variable", "Rate fixed for up to 1 year"),
        ("mortgage_fixed", "Rate fixed for over 10 years"),
        ("inflation", "Inflation, last 12 months"),
    )
    with st.container(horizontal=True, key="cards_economy"):
        for key, label in shown:
            values = series(economy, key)
            change = change_in_a_year(values)
            st.metric(
                label, f"{values.iloc[-1]:.2f}%" if key != "inflation" else f"{values.iloc[-1]:.1f}%",
                border=True, delta_color="off",
                delta=None if change is None else f"{change:+.2f} percentage points in a year",
                help=f"Latest month: {values.index[-1]:%B %Y}",
            )

    theme.section("Mortgage rates", "money", "account_balance")
    figure = go.Figure()
    since = series(economy, "mortgage_average").index[0]
    _line(figure, series(economy, "mortgage_average"), "Average rate on new mortgage loans", colour["area"])
    _line(figure, series(economy, "mortgage_variable"), "Rate fixed for up to 1 year", colour["violet"], "dash")
    _line(figure, series(economy, "mortgage_fixed"), "Fixed over 10 years", colour["third"], "dashdot")
    policy = series(economy, "policy_rate")
    _line(figure, policy[policy.index >= since], "Nationalbank's policy rate", colour["grey"], "dot")
    theme.plot(figure, 340, hovermode="x unified", yaxis={"ticksuffix": "%"})
    st.caption(
        "New mortgage loans to households, including the mortgage bank's fee. A rate fixed for "
        "longer is usually higher but cannot rise during that period. Source: Danmarks Nationalbank."
    )

    theme.section("Inflation", "daily", "shopping_cart")
    inflation = series(economy, "inflation")
    figure = go.Figure(go.Scatter(
        x=inflation.index, y=inflation, mode="lines", fill="tozeroy", name="Inflation",
        line={"color": colour["violet"], "width": 2}, hovertemplate="%{y:.1f}%<extra></extra>",
    ))
    theme.plot(figure, 240, hovermode="x unified", yaxis={"ticksuffix": "%"})
    st.caption("How much consumer prices rose over the previous twelve months. Source: Statistics Denmark.")

    kind = housing.PROPERTY_TYPES[pick.kind]
    theme.section(f"{kind}: prices in today's money", "nature", "trending_up")
    frame = real_prices(data, pick.kind)
    figure = go.Figure()
    _line(figure, frame.set_index("date").paid, "Price paid", colour["area"], unit=" DKK")
    _line(figure, frame.set_index("date").today, "In today's money", colour["violet"], unit=" DKK")
    figure.update_traces(hovertemplate="%{y:,.0f} DKK")
    theme.plot(figure, 320, hovermode="x unified", yaxis={"rangemode": "tozero"})
    peak = frame.loc[frame[frame.date < "2012-01-01"].today.idxmax()]
    now = frame.iloc[-1]
    st.markdown(
        f"In today's money, a square metre cost DKK {peak.today:,.0f} at the "
        f"{peak.date.year} peak and costs DKK {now.paid:,.0f} now, "
        f"{abs(now.paid / peak.today - 1):.0%} {'more' if now.paid > peak.today else 'less'}."
    )
    st.caption(
        "All Denmark, per square metre. Today's money: each past price raised by the rise in "
        "consumer prices since then. Our calculation from Finans Danmark and Statistics Denmark."
    )
