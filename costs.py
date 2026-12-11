"""Can I afford it? A mortgage estimate at today's rates, and what prices have done since
you bought."""

import math

import pandas as pd
import streamlit as st

import finder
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


def budget_for(limit: float) -> float:
    """The finder's price filter (DKK million, in steps of a quarter) within ``limit``."""
    return min(max(math.floor(limit / 250_000) * 0.25, 0.5), 15.0)


def within_budget(data, kind: str, size: int, budget: float) -> tuple[int, int]:
    """How many municipalities the finder will show at this budget, of how many priced."""
    frame = finder.table(data, kind, size)
    free = finder.NO_LIMIT
    keep, _ = finder.matches(frame, free["within"], budget, free["km"], free["safe"], free["green"])
    return int(keep.sum()), int(frame.home.notna().sum())


def _show_matches(budget: float, size: int) -> None:
    """Open the finder showing exactly what this page counted: no other filter left on."""
    finder.reset()
    st.session_state.update(view="find", budget=budget, size=size)
    # Streamlit writes a value set by code into the address only for a slider already on
    # screen, so a link copied now would lose the budget.
    st.query_params["budget"] = f"{budget:g}"


def _starting_rate(economy: pd.DataFrame) -> float:
    return round(latest_rate(economy, "mortgage_average")[0] * 20) / 20


def reset(data) -> None:
    """Every figure on this page back to where it starts."""
    st.session_state.update(
        down=rules.MIN_DOWN_PAYMENT, rate=_starting_rate(data.economy), years=rules.MAX_YEARS,
        pay=DEFAULT_INCOME, bought=int(data.latest["0111"].year.iloc[0]) - 5,
    )


def _number(label, key, default, low, high, step, column, fmt=None, help=None):
    if key not in st.session_state and key not in st.query_params:
        st.session_state[key] = default
    return column.slider(label, low, high, key=key, step=step, format=fmt, help=help,
                         bind="query-params", persist_state="session")


def draw(data, pick) -> None:
    kind = housing.PROPERTY_TYPES[pick.kind]
    name = data.names[pick.area]
    latest = data.latest[pick.kind]
    st.markdown(f"#### Affordability in {name}")
    average, month = latest_rate(data.economy, "mortgage_average")

    # An income is personal: it stays in this visit and is never put into the address.
    if "pay" not in st.session_state:
        st.session_state["pay"] = DEFAULT_INCOME
    income = st.number_input(
        "Your household's income a month after tax, DKK", min_value=5_000, max_value=1_000_000,
        step=1_000, key="pay", persist_state="session",
        help="Used only for this page and not stored or shared.",
    )
    example = income == DEFAULT_INCOME
    yours = f"the example income of DKK {DEFAULT_INCOME:,}" if example else "your income"

    a, b = st.columns(2)
    size = _number(f"Size of home, m² ({kind.lower()})", "size", 100, 40, 220, 5, a)
    down = _number("Down payment, % of the price", "down", rules.MIN_DOWN_PAYMENT,
                   rules.MIN_DOWN_PAYMENT, 50, 1, b,
                   help=f"Lenders normally ask for at least {rules.MIN_DOWN_PAYMENT}%.")
    rate = _number("Interest rate, % a year", "rate", _starting_rate(data.economy), 0.5, 10.0, 0.05, a,
                   fmt="%g", help=f"Starts at the average for new mortgage loans, {average:.2f}% in {month}.")
    years = _number("Years to repay", "years", rules.MAX_YEARS, 10, rules.MAX_YEARS, 5, b)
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
            st.metric("Loan payment a month, DKK", f"{monthly:,.0f}", border=True,
                      help="Interest and repayment only: property taxes, insurance and bills come on top.")
            st.metric("Share of example income" if example else "Share of your income",
                      f"{share:.0%}", border=True)
            st.metric("Cash to buy, DKK", f"{cash + deed + mortgage:,.0f}", border=True,
                      help="Down payment and the two registration fees, broken down below.")
        takes = f"the loan payment takes {share:.0%} of {yours}, before property taxes and bills"
        if share <= COMFORTABLE:
            st.success(f"Comfortable: {takes}. A limit of 30% is often used as a guide.")
        elif share <= STRETCHED:
            st.warning(f"Tight: {takes}. That is above the 30% often used as a guide.")
        else:
            st.error(f"Very tight: {takes}. That is above 40%.")
        covered = rules.LOAN_LIMIT[pick.kind]
        by_bank = price - cash - price * covered / 100
        if by_bank > 0:
            extra = monthly_payment(by_bank, rate + 1, years) - monthly_payment(by_bank, rate, years)
            st.caption(
                f"A mortgage lender covers at most {covered}% of the price, so a bank would lend "
                f"the other DKK {by_bank:,.0f}, usually at a higher rate than the one above: "
                f"each extra point on that part adds about DKK {extra:,.0f} a month."
            )

        rows = ["| If the rate is | A month, DKK | Of your income |", "|:---|---:|---:|"]
        for step, words in ((-1, "1 percentage point lower"), (0, "as chosen"), (1, "1 percentage point higher"), (2, "2 percentage points higher")):
            other = max(rate + step, 0)
            payment = monthly_payment(price - cash, other, years)
            rows.append(f"| {other:.2f}% ({words}) | {payment:,.0f} | {payment / income:.0%} |")
        st.markdown("\n".join(rows).replace("Of your income", "Of the income"))

        theme.section("Cash needed at purchase", "homes", "calculate")
        st.markdown(
            "| What | DKK |\n|:---|---:|\n"
            f"| Down payment ({down}%) | {cash:,.0f} |\n"
            f"| Registering the deed ({rules.DEED_FEE[1]:.1%} + {rules.DEED_FEE[0]:,}) | {deed:,.0f} |\n"
            f"| Registering the loan ({rules.MORTGAGE_FEE[1]:.2%} + {rules.MORTGAGE_FEE[0]:,}) | {mortgage:,.0f} |\n"
            f"| **Together** | **{cash + deed + mortgage:,.0f}** |"
        )
        st.caption(
            "Also set money aside for your own adviser, your half of the change-of-ownership "
            "insurance and moving."
        )

    limit = affordable_price(income, rate, years, down)
    budget = budget_for(limit)
    within, priced = within_budget(data, pick.kind, size, budget)
    theme.section("What your income can buy", "money", "map")
    st.markdown(
        f"To keep the loan payment within 30% of {yours}, a home can cost up to about "
        f"**DKK {limit / 1e6:.2f} million**. With a budget of DKK {budget:g} million, a {size} m² "
        f"home is within reach at the typical price in **{within} of {priced} municipalities** with a price."
    )
    st.button("Show these municipalities on the map", on_click=_show_matches, args=(budget, size))

    theme.section("If you already own a home here", "people", "real_estate_agent")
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
            st.metric("Price change", housing.signed(nominal), border=True)
            st.metric("Change after inflation", housing.signed(real), border=True,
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
