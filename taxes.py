"""Taxes: what a municipality charges and how that has changed since 2007."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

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
        "Area": [data.groups[c] for c in wide.index],
        "Land tax": wide[("land", year)],
        "Land tax, change": wide[("land", year)] - wide[("land", year - 1)],
        "Income tax %": wide[("municipal", year)],
        "Church tax %": wide[("church", year)],
    })
    return frame.sort_values(["Land tax", "Municipality"], ignore_index=True)


def _chart(data, lines, tax: str, suffix: str, split: bool) -> None:
    """One line per area. With ``split`` the lines break at the reform, never joining it."""
    figure = go.Figure()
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
               xaxis={"tickformat": "d"}, yaxis={"rangemode": "tozero" if split else "normal",
                                                 "ticksuffix": "" if split else "%"})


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
                )
        if pick.area in data.towns:
            lower = int((table["Land tax"] < land[year]).sum())
            st.markdown(
                f"**{lower} of the other {len(table) - 1} municipalities** charge a lower land "
                f"tax rate than {name}."
            )

    theme.section("Land tax rate since 2007, per 1,000", "money", "🌍")
    _chart(data, lines, "land", " per 1,000", split=True)
    st.caption(
        f"Paid every year on the value of the ground. In {REFORM} the tax moved to new land "
        "valuations, so a rate before that year cannot be compared with one after it: a lower "
        "rate does not by itself mean a lower bill. Source: Statistics Denmark, PSKAT."
    )

    theme.section("Municipal income tax since 2007", "people", "💼")
    _chart(data, lines, "municipal", "%", split=False)
    st.caption(
        "The share of taxable income that goes to the municipality where you live, so it follows "
        "you when you move. The scale does not start at zero. Source: Statistics Denmark, PSKAT."
    )

    theme.section(f"Every municipality, {year}", "nature", "📋")
    st.dataframe(
        table, hide_index=True, height=420,
        column_config={
            "Land tax": st.column_config.NumberColumn(format="%.1f", help="Per 1,000"),
            "Land tax, change": st.column_config.NumberColumn(format="%+.1f", help=f"Since {year - 1}"),
            "Income tax %": st.column_config.NumberColumn(format="%.2f"),
            "Church tax %": st.column_config.NumberColumn(
                format="%.2f", help="Paid only by members of the Church of Denmark"
            ),
        },
    )
    st.caption("Lowest land tax first. Tap a column heading to sort by it.")
