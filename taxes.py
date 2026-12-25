"""Taxes: what a municipality charges, how that has changed, and what a home would pay."""

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import device
import i18n
import regions
import rules
import area_profile
import theme
from i18n import mark, t

REFORM = 2024  # a new basis for land tax: rates before and after cannot be compared
KINDS = {"land": mark("Land tax"), "municipal": mark("Municipal income tax"), "church": mark("Church tax")}


def history(data, area: str, tax: str) -> pd.Series:
    """One area's rate by year, oldest first; empty where none is set."""
    if area == area_profile.MEDIAN:
        part = data.taxes[data.taxes.area_code.isin(data.towns) & (data.taxes.tax == tax)]
        middle = part.groupby("year").rate.median().sort_index()
        return pd.Series(middle.to_numpy(), index=middle.index.to_numpy())
    part = data.taxes[(data.taxes.area_code == area) & (data.taxes.tax == tax)].sort_values("year")
    return pd.Series(part.rate.to_numpy(), index=part.year.to_numpy())


def every_municipality(data, year: int | None = None) -> pd.DataFrame:
    """One year's rates of every municipality (the newest by default), with the change in land tax since the
    year before. No change is worked into the reform year: its rates stand on another basis."""
    year = year or int(data.taxes.year.max())
    wide = data.taxes[data.taxes.area_code.isin(data.towns)].pivot(
        index="area_code", columns=["tax", "year"], values="rate"
    )
    # The headings are English keys, translated where the table is drawn.
    mark("Municipality"), mark("Land tax, change"), mark("Municipal income tax %"), mark("Church tax %")
    held = ("land", year - 1) in wide.columns and year != REFORM
    frame = pd.DataFrame({
        "Municipality": [data.names[c] for c in wide.index],
        "Land tax": wide[("land", year)],
        "Land tax, change": wide[("land", year)] - (wide[("land", year - 1)] if held else float("nan")),
        "Municipal income tax %": wide[("municipal", year)],
        "Church tax %": wide[("church", year)],
    })
    return frame.sort_values(["Land tax", "Municipality"], ignore_index=True)


def _chart(data, lines, tax: str, suffix: str, split: bool) -> None:
    """One line per area. With ``split`` the lines break at the reform, never joining it."""
    figure = go.Figure()
    top = max((history(data, area, tax).max() for area, *_ in lines
               if not history(data, area, tax).empty), default=1)
    for area, name, colour, dash in lines:
        rates = history(data, area, tax)
        if rates.empty:
            continue
        parts = [rates[rates.index < REFORM], rates[rates.index >= REFORM]] if split else [rates]
        for number, part in enumerate(parts):
            figure.add_scatter(
                x=part.index, y=part, name=name, legendgroup=area,
                showlegend=number == 0, mode="lines+markers", marker={"color": colour, "size": 5},
                line={"color": colour, "width": 2.4, "dash": dash},
                hovertemplate="%{y:.2f}" + suffix,
            )
    if split:
        figure.add_vline(x=REFORM - 0.5, line_dash="dot", line_color=theme.colours()["grey"])
        figure.add_annotation(x=REFORM - 0.5, y=1, yref="paper", text=t("new system") + " ", showarrow=False,
                              xanchor="right", font={"color": theme.colours()["grey"]})
    theme.plot(figure, 300, hovermode="x unified", showlegend=True,
               xaxis={"tickformat": "d"},
               yaxis={"range": [0, top * 1.22]} if split else {"ticksuffix": "%"})


STARTING = {"valuation": 3_000_000, "land_value": 1_000_000}


def reset() -> None:
    st.session_state.update(STARTING)


def calculator(data, pick, rate, year: int, past: bool = False) -> None:
    """The two yearly property taxes on one home, from its public valuation."""
    theme.section(t("Property taxes on one home"), "homes", "calculate")
    st.markdown(t(
        "Look up the address on the "
        "[public valuation portal](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/) "
        "and type in its two figures."
    ))
    a, b = st.columns(2)
    for key, start in STARTING.items():
        if key not in st.session_state:
            st.session_state[key] = start
    valuation = a.number_input(t("Property value (ejendomsværdi), DKK"), 0, 200_000_000, step=100_000,
                               key="valuation", persist_state="session")
    land_value = b.number_input(t("Land value (grundværdi), DKK"), 0, 200_000_000, step=50_000,
                                key="land_value", persist_state="session")
    on_value = rules.value_tax(valuation)
    on_land = None if rate is None else rules.land_tax(land_value, rate)
    total = None if on_land is None else on_value + on_land
    with st.container(horizontal=True, key="cards_bill"):
        st.metric(t("Property value tax a year, DKK"), i18n.number(on_value), border=True)
        st.metric(t("Land tax a year, DKK"), "—" if on_land is None else i18n.number(on_land), border=True)
        st.metric(t("Both, a year, DKK"), "—" if total is None else i18n.number(total), border=True)
        st.metric(t("Both, a month, DKK"), "—" if total is None else i18n.number(total / 12), border=True)
    if rate is None:
        st.caption(t("Pick a municipality above, because land tax depends on where the home is."))
    note = t(
        "{year} rules. Both taxes are charged on {share:.0%} of the public "
        "valuation. Property value tax is {low} per 1,000, and "
        "{high:.0f} on the taxable amount above DKK "
        "{threshold:,}. As a new buyer you do not take over any tax rebate "
        "the seller has. Reductions for pensioners are not included, and a preliminary "
        "valuation can change the bill later.",
        year=year, share=rules.TAXABLE_SHARE, low=rules.VALUE_TAX_LOW, high=rules.VALUE_TAX_HIGH,
        threshold=rules.VALUE_TAX_THRESHOLD,
    )
    st.caption(note)
    if past:
        st.caption(t("The calculator uses the newest rates and rules ({year}), whatever year the page shows.",
                     year=year))
    if rules.out_of_date(dt.date.today()):
        st.warning(t("These tax rules have not been checked this year and may have changed."))


def draw(data, pick) -> None:
    colour = theme.colours()
    name = data.names[pick.area]
    newest = int(data.taxes.year.max())
    year = newest if pick.period == "latest" else int(pick.period)
    table = every_municipality(data, year)
    st.markdown("#### " + t("What you pay in tax in {name}", name=name))

    lines = area_profile.compared_lines(data, pick)

    land, income, church = (history(data, pick.area, k) for k in KINDS)
    if land.empty or year not in land.index:
        st.info(t(
            "Each municipality sets its own rates, so there is none for this wider area. "
            "Pick a municipality, or compare them all in the table below."
        ))
    else:
        with st.container(horizontal=True, key="cards_tax"):
            for label, rates, words, comparable in (
                (t("Land tax {year}", year=year), land, mark("{rate:.1f} per 1,000"), year != REFORM),
                (t("Municipal income tax {year}", year=year), income, mark("{rate:.2f}%"), True),
                (t("Church tax {year}", year=year), church, mark("{rate:.2f}%"), True),
            ):
                now, before = rates.get(year), rates.get(year - 1) if comparable else None
                change = None if before is None else now - before
                st.metric(
                    label, "—" if now is None else t(words, rate=now), border=True,
                    delta=None if change is None else
                    (t("unchanged") if abs(change) < 0.005
                     else t("{change:+.2f} on {year}", change=change, year=year - 1)),
                    delta_color="off",
                    delta_arrow="off" if change is None or abs(change) < 0.005 else "auto",
                )
        if pick.area in data.towns:
            lower = int((table["Land tax"] < land[year]).sum())
            words = (mark("**{lower} of the other {count} municipalities** charge a lower land "
                          "tax rate than {name}.") if year == newest else
                     mark("**{lower} of the other {count} municipalities** charged a lower land "
                          "tax rate than {name} in {year}."))
            if lower == 1:
                words = (mark("**One of the other {count} municipalities** charges a lower land tax rate than "
                              "{name}.") if year == newest else
                         mark("**One of the other {count} municipalities** charged a lower land tax rate than "
                              "{name} in {year}."))
            st.markdown(t(words, lower=lower, count=len(table) - 1, name=name, year=year))

    calculator(data, pick, None if land.empty else land.get(newest), newest, past=year != newest)

    theme.section(t("Land tax rate since 2007, per 1,000"), "money", "public")
    _chart(data, lines, "land", t(" per 1,000"), split=True)
    st.caption(t(
        "Paid every year on the value of the ground. In {year} the tax moved to new land "
        "valuations, so a rate before that year cannot be compared with one after it, and a lower "
        "rate does not by itself mean a lower bill. Source: Statistics Denmark, PSKAT.", year=REFORM,
    ))

    theme.section(t("Municipal income tax since 2007"), "people", "work")
    _chart(data, lines, "municipal", i18n.percent_gap() + "%", split=False)
    st.caption(t(
        "The share of taxable income that goes to the municipality where you live, so it follows "
        "you when you move. The scale does not start at zero. Source: Statistics Denmark, PSKAT."
    ))

    theme.section(t("Every municipality, {year}", year=year), "nature", "table_rows")
    if table["Land tax, change"].isna().all():  # an empty column says nothing
        table = table.drop(columns="Land tax, change")
        if year == REFORM:
            st.caption(t("No change in land tax is shown for {year}: it moved to a new basis that year.", year=year))
    headings = {name: t(name) for name in ("Municipality", "Land tax", "Land tax, change",
                                          "Municipal income tax %", "Church tax %")}
    code_of = {data.names[c]: c for c in data.towns}
    order = [code_of[n] for n in table["Municipality"]]
    kept = regions.rows(data, order, pick.area)
    shown = table.iloc[kept].reset_index(drop=True).rename(columns=headings)
    tall = regions.height(kept, most=11)
    if device.phone():
        theme.phone_table(shown, {headings["Land tax"]: "%g", headings["Land tax, change"]: "%+g",
                                  headings["Municipal income tax %"]: "%g", headings["Church tax %"]: "%g"},
                          height=tall)
    else:
        st.dataframe(
            shown, hide_index=True, height=tall, placeholder=theme.MISSING,
            column_config={
                headings["Land tax"]: st.column_config.NumberColumn(format="%g", help=t("Per 1,000")),
                headings["Land tax, change"]: st.column_config.NumberColumn(
                    format="%+g", help=t("Since {year}", year=year - 1)),
                headings["Municipal income tax %"]: st.column_config.NumberColumn(format="%g"),
                headings["Church tax %"]: st.column_config.NumberColumn(
                    format="%g", help=t("Paid only by members of the Church of Denmark")
                ),
            },
        )
    st.caption(theme.hint(mark("Lowest land tax first. Tap a column heading to sort by it."),
                          mark("Lowest land tax first.")))
