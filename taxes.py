"""Taxes: what a municipality charges, how that has changed, and what a home would pay."""

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import rules
import theme

REFORM = 2024  # a new basis for land tax: rates before and after cannot be compared
KINDS = {"land": "Land tax", "municipal": "Municipal income tax", "church": "Church tax"}


def history(data, area: str, tax: str) -> pd.Series:
    """One area's rate by year, oldest first; empty where none is set."""
    part = data.taxes[(data.taxes.area_code == area) & (data.taxes.tax == tax)].sort_values("year")
    return pd.Series(part.rate.to_numpy(), index=part.year.to_numpy())


def every_municipality(data) -> pd.DataFrame:
    """The newest rates of every municipality, with the change since the year before."""
    year = int(data.taxes.year.max())
    wide = data.taxes[data.taxes.area_code.isin(data.towns)].pivot(
        index="area_code", columns=["tax", "year"], values="rate"
    )
    frame = pd.DataFrame({
        "Municipality": [data.names[c] for c in wide.index],
        "Land tax": wide[("land", year)],
        "Land tax, change": wide[("land", year)] - wide[("land", year - 1)],
        "Municipal income tax %": wide[("municipal", year)],
        "Church tax %": wide[("church", year)],
    })
    return frame.sort_values(["Land tax", "Municipality"], ignore_index=True)


def _chart(data, lines, tax: str, suffix: str, split: bool) -> None:
    """One line per area. With ``split`` the lines break at the reform, never joining it."""
    figure = go.Figure()
    top = max((history(data, area, tax).max() for area, _, _ in lines
               if not history(data, area, tax).empty), default=1)
    for area, colour, dash in lines:
        rates = history(data, area, tax)
        if rates.empty:
            continue
        parts = [rates[rates.index < REFORM], rates[rates.index >= REFORM]] if split else [rates]
        for number, part in enumerate(parts):
            figure.add_scatter(
                x=part.index, y=part, name=data.names[area], legendgroup=area,
                showlegend=number == 0, mode="lines+markers", marker={"color": colour, "size": 5},
                line={"color": colour, "width": 2.4, "dash": dash},
                hovertemplate="%{y:.2f}" + suffix,
            )
    if split:
        figure.add_vline(x=REFORM - 0.5, line_dash="dot", line_color=theme.colours()["grey"])
        figure.add_annotation(x=REFORM - 0.5, y=1, yref="paper", text="new system ", showarrow=False,
                              xanchor="right", font={"color": theme.colours()["grey"]})
    theme.plot(figure, 300, hovermode="x unified", showlegend=True,
               xaxis={"tickformat": "d"},
               yaxis={"range": [0, top * 1.22]} if split else {"ticksuffix": "%"})


STARTING = {"valuation": 3_000_000, "land_value": 1_000_000}


def reset() -> None:
    st.session_state.update(STARTING)


def calculator(data, pick, rate, year: int) -> None:
    """The two yearly property taxes on one home, from its public valuation."""
    theme.section("Property taxes on one home", "homes", "calculate")
    st.markdown(
        "Look up the address on the "
        "[public valuation portal](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/) "
        "and type in its two figures."
    )
    a, b = st.columns(2)
    for key, start in STARTING.items():
        if key not in st.session_state:
            st.session_state[key] = start
    valuation = a.number_input("Property value (ejendomsværdi), DKK", 0, 200_000_000, step=100_000,
                               key="valuation", persist_state="session")
    land_value = b.number_input("Land value (grundværdi), DKK", 0, 200_000_000, step=50_000,
                                key="land_value", persist_state="session")
    on_value = rules.value_tax(valuation)
    on_land = None if rate is None else rules.land_tax(land_value, rate)
    total = None if on_land is None else on_value + on_land
    with st.container(horizontal=True, key="cards_bill"):
        st.metric("Property value tax a year, DKK", f"{on_value:,.0f}", border=True)
        st.metric("Land tax a year, DKK", "—" if on_land is None else f"{on_land:,.0f}", border=True)
        st.metric("Both, a year, DKK", "—" if total is None else f"{total:,.0f}", border=True)
        st.metric("Both, a month, DKK", "—" if total is None else f"{total / 12:,.0f}", border=True)
    if rate is None:
        st.caption("Pick a municipality above, because land tax depends on where the home is.")
    note = (
        f"{year} rules. Both taxes are charged on {rules.TAXABLE_SHARE:.0%} of the public "
        f"valuation. Property value tax is {rules.VALUE_TAX_LOW} per 1,000, and "
        f"{rules.VALUE_TAX_HIGH:.0f} on the taxable amount above DKK "
        f"{rules.VALUE_TAX_THRESHOLD:,}. As a new buyer you do not take over any tax rebate "
        "the seller has. Reductions for pensioners are not included, and a preliminary "
        "valuation can change the bill later."
    )
    st.caption(note)
    if rules.out_of_date(dt.date.today()):
        st.warning("These tax rules have not been checked this year and may have changed.")


def draw(data, pick) -> None:
    colour = theme.colours()
    name = data.names[pick.area]
    year = int(data.taxes.year.max())
    table = every_municipality(data)
    st.markdown(f"#### What you pay in tax in {name}")

    lines = [(pick.area, colour["area"], "solid")]
    if pick.other:
        lines.append((pick.other, colour["other"], "solid"))
    if "000" not in (pick.area, pick.other):
        lines.append(("000", colour["grey"], "dot"))

    land, income, church = (history(data, pick.area, k) for k in KINDS)
    if land.empty or year not in land.index:
        st.info(
            "Each municipality sets its own rates, so there is none for this wider area. "
            "Pick a municipality, or compare them all in the table below."
        )
    else:
        with st.container(horizontal=True, key="cards_tax"):
            for label, rates, words in (
                (f"Land tax {year}", land, "{:.1f} per 1,000"),
                (f"Municipal income tax {year}", income, "{:.2f}%"),
                (f"Church tax {year}", church, "{:.2f}%"),
            ):
                now, before = rates.get(year), rates.get(year - 1)
                change = None if before is None else now - before
                st.metric(
                    label, "—" if now is None else words.format(now), border=True,
                    delta=None if change is None else
                    ("unchanged" if abs(change) < 0.005 else f"{change:+.2f} on {year - 1}"),
                    delta_color="off",
                    delta_arrow="off" if change is None or abs(change) < 0.005 else "auto",
                )
        if pick.area in data.towns:
            lower = int((table["Land tax"] < land[year]).sum())
            st.markdown(
                f"**{lower} of the other {len(table) - 1} municipalities** charge a lower land "
                f"tax rate than {name}."
            )

    calculator(data, pick, None if land.empty else land.get(year), year)

    theme.section("Land tax rate since 2007, per 1,000", "money", "public")
    _chart(data, lines, "land", " per 1,000", split=True)
    st.caption(
        f"Paid every year on the value of the ground. In {REFORM} the tax moved to new land "
        "valuations, so a rate before that year cannot be compared with one after it, and a lower "
        "rate does not by itself mean a lower bill. Source: Statistics Denmark, PSKAT."
    )

    theme.section("Municipal income tax since 2007", "people", "work")
    _chart(data, lines, "municipal", "%", split=False)
    st.caption(
        "The share of taxable income that goes to the municipality where you live, so it follows "
        "you when you move. The scale does not start at zero. Source: Statistics Denmark, PSKAT."
    )

    theme.section(f"Every municipality, {year}", "nature", "table_rows")
    st.dataframe(
        table, hide_index=True, height=420,
        column_config={
            "Land tax": st.column_config.NumberColumn(format="%g", help="Per 1,000"),
            "Land tax, change": st.column_config.NumberColumn(format="%+g", help=f"Since {year - 1}"),
            "Municipal income tax %": st.column_config.NumberColumn(format="%g"),
            "Church tax %": st.column_config.NumberColumn(
                format="%g", help="Paid only by members of the Church of Denmark"
            ),
        },
    )
    st.caption("Lowest land tax first. Tap a column heading to sort by it.")
