"""Can I afford it? A mortgage estimate at today's rates, and what prices have done since
you bought."""

import math

import pandas as pd
import streamlit as st

import housing
import rules
import theme
import views

COMFORTABLE, STRETCHED = 0.30, 0.40  # shares of income after tax: rules of thumb, not rules
DEFAULT_INCOME = 50_000


def monthly_payment(loan: float, yearly_rate: float, years: int) -> float:
    """The level monthly payment that clears ``loan`` in ``years`` at ``yearly_rate`` %."""
    months, rate = years * 12, yearly_rate / 100 / 12
    if rate == 0:
        return loan / months
    return loan * rate / (1 - (1 + rate) ** -months)


def affordable_price(income: float, rate: float, years: int, down: float,
                     share: float = COMFORTABLE) -> float:
    """The dearest home whose monthly payment stays within ``share`` of ``income``."""
    loan = share * income / monthly_payment(1, rate, years)
    return loan / (1 - down / 100)


def latest_rate(economy: pd.DataFrame, series: str) -> tuple[float, str]:
    part = economy[economy.series == series]
    row = part.loc[part.month.idxmax()]
    return float(row.value), row.month


def since(data, area: str, kind: str, year: int):
    """Price per m² then and now for the latest quarter of the year, and prices in general.

    Returns (then, now, rise in consumer prices as a factor) or None when a figure is
    missing.
    """
    latest = data.latest[kind]
    quarter = int(latest.quarter.iloc[0])
    series = data.m2[(data.m2.area_code == area) & (data.m2.property_code == kind)
                     & (data.m2.quarter == quarter)].set_index("year").price_per_m2
    then, now = series.get(year), latest.price_per_m2.get(area)
    index = data.economy[data.economy.series == "consumer_prices"].set_index("month").value
    middle = f"{quarter * 3 - 1:02d}"
    cpi_then = index.get(f"{year}-{middle}")
    cpi_now = index.get(f"{int(latest.year.iloc[0])}-{middle}")
    if any(v is None or pd.isna(v) for v in (then, now, cpi_then, cpi_now)):
        return None
    return float(then), float(now), float(cpi_now / cpi_then)


def _show_matches(budget: float) -> None:
    st.session_state["view"] = "find"
    st.session_state["budget"] = budget


def _number(label, key, default, low, high, step, column, fmt=None, help=None):
    if key not in st.session_state and key not in st.query_params:
        st.session_state[key] = default
    return column.slider(label, low, high, key=key, step=step, format=fmt, help=help,
                         bind="query-params", persist_state="session")


def draw(data, pick) -> None:
    kind = housing.PROPERTY_TYPES[pick.kind]
    name = data.names[pick.area]
    latest = data.latest[pick.kind]
    st.markdown(f"#### Can you afford a home in {name}?")
    average, month = latest_rate(data.economy, "mortgage_average")

    a, b = st.columns(2)
    size = _number(f"Size of home, m² ({kind.lower()})", "size", 100, 40, 220, 5, a)
    down = _number("Down payment, % of the price", "down", rules.MIN_DOWN_PAYMENT,
                   rules.MIN_DOWN_PAYMENT, 50, 1, b,
                   help=f"Lenders normally ask for at least {rules.MIN_DOWN_PAYMENT}%.")
    rate = _number("Interest rate, % a year", "rate", round(average * 20) / 20, 0.5, 10.0, 0.05, a,
                   fmt="%.2f", help=f"Starts at the average for new mortgage loans, {average:.2f}% in {month}.")
    years = _number("Years to repay", "years", rules.MAX_YEARS, 10, rules.MAX_YEARS, 5, b)
    # An income is personal: it stays in this visit and is never put into the address.
    if "pay" not in st.session_state:
        st.session_state["pay"] = DEFAULT_INCOME
    income = st.number_input(
        "Your household's income a month after tax, DKK", min_value=5_000, max_value=1_000_000,
        step=1_000, key="pay", persist_state="session",
        help="Used only for this page and not stored or shared.",
    )

    price_m2 = latest.price_per_m2.get(pick.area)
    if price_m2 is None or pd.isna(price_m2):
        st.warning(f"No price per square metre is published for {kind.lower()} in {name} this quarter.")
        wider = views.wider_with_price(data, pick.area, pick.kind)
        if wider:
            st.button(f"Show {data.names[wider]} instead", on_click=views.show, args=(wider,))
    else:
        price = float(price_m2) * size
        cash = price * down / 100
        deed, mortgage = rules.deed_fee(price), rules.mortgage_fee(price - cash)
        monthly = monthly_payment(price - cash, rate, years)
        share = monthly / income
        with st.container(horizontal=True, key="cards_cost"):
            st.metric("Price of this home, DKK", f"{price:,.0f}", border=True)
            st.metric("Mortgage a month, DKK", f"{monthly:,.0f}", border=True)
            st.metric("Share of your income", f"{share:.0%}", border=True)
            st.metric("Cash to buy, DKK", f"{cash + deed + mortgage:,.0f}", border=True,
                      help="Down payment and the two registration fees, broken down below.")
        if share <= COMFORTABLE:
            st.success(f"Comfortable: the mortgage takes {share:.0%} of your income, within the 30% often used as a guide.")
        elif share <= STRETCHED:
            st.warning(f"A stretch: the mortgage takes {share:.0%} of your income, above the 30% often used as a guide.")
        else:
            st.error(f"Heavy: the mortgage takes {share:.0%} of your income.")

        rows = ["| If the rate is | A month, DKK | Of your income |", "|:---|---:|---:|"]
        for step, words in ((-1, "1 point lower"), (0, "as chosen"), (1, "1 point higher"), (2, "2 points higher")):
            other = max(rate + step, 0)
            payment = monthly_payment(price - cash, other, years)
            rows.append(f"| {other:.2f}% ({words}) | {payment:,.0f} | {payment / income:.0%} |")
        st.markdown("\n".join(rows))

        theme.section("Cash you need on the day", "homes", "🧮")
        st.markdown(
            "| What | DKK |\n|:---|---:|\n"
            f"| Down payment ({down}%) | {cash:,.0f} |\n"
            f"| Registering the deed ({rules.DEED_FEE[1]:.1%} + {rules.DEED_FEE[0]:,}) | {deed:,.0f} |\n"
            f"| Registering the loan ({rules.MORTGAGE_FEE[1]:.2%} + {rules.MORTGAGE_FEE[0]:,}) | {mortgage:,.0f} |\n"
            f"| **Together** | **{cash + deed + mortgage:,.0f}** |"
        )
        st.caption(
            "Also set money aside for your own adviser, your half of the change-of-ownership "
            "insurance and moving. A mortgage-credit loan covers at most "
            f"{rules.LOAN_LIMIT[pick.kind]}% of the value of {kind.lower()}; the rest above your "
            "down payment is usually a bank loan at a higher rate."
        )

    limit = affordable_price(income, rate, years, down)
    prices = latest.price_per_m2.reindex(data.towns).dropna() * size
    within = int((prices <= limit).sum())
    theme.section("Where your income reaches", "money", "🗺️")
    st.markdown(
        f"To keep the mortgage within 30% of your income, a home can cost up to about "
        f"**DKK {limit / 1e6:.2f} million**. A {size} m² home costs that or less in "
        f"**{within} of {len(prices)} municipalities** with a price."
    )
    budget = min(max(math.floor(limit / 250_000) * 0.25, 0.5), 15.0)
    st.button("Show them on the map", on_click=_show_matches, args=(budget,), type="primary")

    theme.section("Already own a home here?", "people", "🏡")
    last = int(latest.year.iloc[0])
    options = list(range(2004, last))
    if "bought" not in st.session_state and "bought" not in st.query_params:
        st.session_state["bought"] = last - 5
    year = st.selectbox("Year you bought", options[::-1], key="bought", bind="query-params",
                        persist_state="session")
    found = since(data, pick.area, pick.kind, year)
    if found is None:
        st.caption(f"No price is published for {kind.lower()} in {name} for that comparison.")
    else:
        then, now, general = found
        nominal = (now / then - 1) * 100
        real = (now / then / general - 1) * 100
        with st.container(horizontal=True, key="cards_own"):
            st.metric(f"Per m² in {year}, DKK", f"{then:,.0f}", border=True)
            st.metric("Per m² now, DKK", f"{now:,.0f}", border=True)
            st.metric("Change", f"{nominal:+.0f}%", border=True)
            st.metric("Change after inflation", f"{real:+.0f}%", border=True,
                      help="What is left once the general rise in consumer prices is taken out.")
        st.caption(
            f"The typical price of {kind.lower()} sold in {name}, not the value of your own home."
        )
    st.caption(
        "An estimate, not an offer of credit or advice. It uses one rate for the whole loan "
        "and leaves out property taxes (see Taxes), insurance and heating. If your debts "
        f"come to more than {rules.HIGH_DEBT} times your yearly income before tax, some loan "
        "types are normally refused. Prices: Finans Danmark. Rates: Danmarks Nationalbank. "
        "Inflation: Statistics Denmark. Fees and limits: Danish law, see Sources."
    )
