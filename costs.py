"""Can I afford it? A mortgage estimate at today's rates, and what prices have done since
you bought."""

import math

import pandas as pd
import streamlit as st

import finder
import housing
import i18n
import market
import rules
import theme
import views
from i18n import mark, t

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


def _unpriced(data) -> str:
    """Why there is no price, said of the period shown."""
    if data.now is None:
        return mark("No price per square metre is published for {kind} in {name} this quarter.")
    return mark("No price per square metre is published for {kind} in {name} for that period.")


def _cost_cards(data, area: str, code: str, size: int, down: int, rate: float, years: int, income: int,
                example: bool) -> None:
    """What a home of one type costs here: the four cards, or why there are none."""
    kind, name = housing.kind_name(code), data.names[area]
    st.markdown("**" + kind + "**")
    per_m2 = data.latest[code].price_per_m2.get(area)
    if per_m2 is None or pd.isna(per_m2):
        st.caption(t(_unpriced(data), kind=kind.lower(), name=name))
        return
    price = float(per_m2) * size
    cash = price * down / 100
    monthly = monthly_payment(price - cash, rate, years)
    with st.container(horizontal=True, key=f"cards_cost_{code}"):
        st.metric(t("Price of this home, DKK"), i18n.number(price), border=True)
        st.metric(t("Loan payment a month, DKK"), i18n.number(monthly), border=True,
                  help=t("Interest and repayment only: property taxes, insurance and bills come on top."))
        st.metric(t("Share of example income") if example else t("Share of your income"),
                  i18n.localise(f"{monthly / income:.0%}"), border=True)
        st.metric(t("Cash to buy, DKK"), i18n.number(cash + rules.deed_fee(price) + rules.mortgage_fee(price - cash)),
                  border=True, help=t("Down payment and the two registration fees, broken down below."))


def draw(data, pick) -> None:
    now = data.now or data  # an owner is compared with the newest price, whatever period the page shows
    kind = housing.kind_name(pick.kind)
    name = data.names[pick.area]
    latest = market.latest_of(data.latest, pick.kind)
    st.markdown("#### " + t("Affordability in {name}", name=name))
    average, month = latest_rate(data.economy, "mortgage_average")

    # An income is personal: it stays in this visit and is never put into the address.
    if "pay" not in st.session_state:
        st.session_state["pay"] = DEFAULT_INCOME
    income = st.number_input(
        t("Your household's income a month after tax, DKK"), min_value=5_000, max_value=1_000_000,
        step=1_000, key="pay", persist_state="session",
        help=t("Used only for this page and not stored or shared."),
    )
    example = income == DEFAULT_INCOME
    yours = t("the example income of DKK {income:,}", income=DEFAULT_INCOME) if example else t("your income")

    a, b = st.columns(2)
    size = _number(t("Size of home, m² ({kind})", kind=kind.lower()), "size", 100, 40, 220, 5, a)
    down = _number(t("Down payment, % of the price"), "down", rules.MIN_DOWN_PAYMENT,
                   rules.MIN_DOWN_PAYMENT, 50, 1, b,
                   help=t("Lenders normally ask for at least {share}%.", share=rules.MIN_DOWN_PAYMENT))
    rate = _number(t("Interest rate, % a year"), "rate", _starting_rate(data.economy), 0.5, 10.0, 0.05, a,
                   fmt="%g", help=t("Starts at the average for new mortgage loans, {rate:.2f}% in {month}.",
                                    rate=average, month=month))
    years = _number(t("Years to repay"), "years", rules.MAX_YEARS, 10, rules.MAX_YEARS, 5, b)
    price_m2 = latest.price_per_m2.get(pick.area)
    if pick.kind == housing.ALL_TYPES:
        for code in housing.PROPERTY_TYPES:
            _cost_cards(data, pick.area, code, size, down, rate, years, income, example)
        st.caption(t("Choose one type for the verdict, the interest-rate table and the cash breakdown."))
    elif price_m2 is None or pd.isna(price_m2):
        st.warning(t(_unpriced(data), kind=kind.lower(), name=name))
        wider = views.wider_with_price(data, pick.area, pick.kind)
        if wider:
            st.button(t("Show {name} instead", name=data.names[wider]), on_click=views.show, args=(wider,))
    else:
        price = float(price_m2) * size
        cash = price * down / 100
        deed, mortgage = rules.deed_fee(price), rules.mortgage_fee(price - cash)
        monthly = monthly_payment(price - cash, rate, years)
        share = monthly / income
        with st.container(horizontal=True, key="cards_cost"):
            st.metric(t("Price of this home, DKK"), i18n.number(price), border=True)
            st.metric(t("Loan payment a month, DKK"), i18n.number(monthly), border=True,
                      help=t("Interest and repayment only: property taxes, insurance and bills come on top."))
            st.metric(t("Share of example income") if example else t("Share of your income"),
                      i18n.localise(f"{share:.0%}"), border=True)
            st.metric(t("Cash to buy, DKK"), i18n.number(cash + deed + mortgage), border=True,
                      help=t("Down payment and the two registration fees, broken down below."))
        takes = {"share": share, "income": yours}
        if share <= COMFORTABLE:
            st.success(t("Comfortable: the loan payment takes {share:.0%} of {income}, before property taxes "
                         "and bills. A limit of 30% is often used as a guide.", **takes))
        elif share <= STRETCHED:
            st.warning(t("Tight: the loan payment takes {share:.0%} of {income}, before property taxes and "
                         "bills. That is above the 30% often used as a guide.", **takes))
        else:
            st.error(t("Very tight: the loan payment takes {share:.0%} of {income}, before property taxes "
                       "and bills. That is above 40%.", **takes))
        covered = rules.LOAN_LIMIT[pick.kind]
        by_bank = price - cash - price * covered / 100
        if by_bank > 0:
            extra = monthly_payment(by_bank, rate + 1, years) - monthly_payment(by_bank, rate, years)
            st.caption(t(
                "A mortgage lender covers at most {covered}% of the price, so a bank would lend the remaining "
                "DKK {by_bank:,.0f}, usually at a higher rate than the one above: each extra point on that "
                "part adds about DKK {extra:,.0f} a month.",
                covered=covered, by_bank=by_bank, extra=extra,
            ))

        rows = [t("| If the rate is | A month, DKK | Of the income |"), "|:---|---:|---:|"]
        for step, words in ((-1, t("1 percentage point lower")), (0, t("as chosen")),
                            (1, t("1 percentage point higher")), (2, t("2 percentage points higher"))):
            other = max(rate + step, 0)
            payment = monthly_payment(price - cash, other, years)
            rows.append(t("| {rate:.2f}% ({words}) | {payment:,.0f} | {share:.0%} |",
                          rate=other, words=words, payment=payment, share=payment / income))
        st.markdown("\n".join(rows))

        theme.section(t("Cash needed at purchase"), "homes", "calculate")
        st.markdown(
            t("| What | DKK |") + "\n|:---|---:|\n"
            + t("| Down payment ({down}%) | {cash:,.0f} |", down=down, cash=cash) + "\n"
            + t("| Registering the deed ({share:.1%} + {fixed:,}) | {fee:,.0f} |",
                share=rules.DEED_FEE[1], fixed=rules.DEED_FEE[0], fee=deed) + "\n"
            + t("| Registering the loan ({share:.2%} + {fixed:,}) | {fee:,.0f} |",
                share=rules.MORTGAGE_FEE[1], fixed=rules.MORTGAGE_FEE[0], fee=mortgage) + "\n"
            + t("| **Together** | **{total:,.0f}** |", total=cash + deed + mortgage)
        )
        st.caption(t(
            "Also set money aside for your own adviser, your half of the change-of-ownership "
            "insurance and moving."
        ))

    if data.now is not None:
        st.caption(t("These are the prices of that period at today's interest rate and rules."))

    limit = affordable_price(income, rate, years, down)
    budget = budget_for(limit)
    within, priced = within_budget(data, pick.kind, size, budget)
    theme.section(t("What your income can buy"), "money", "map")
    st.markdown(t(
        "To keep the loan payment within 30% of {income}, a home can cost up to about "
        "**DKK {limit:.2f} million**. Rounded down to the map's steps of a quarter million, to DKK {budget:g} million, "
        "a {size} m² "
        "home is within reach at the typical price in **{within} of {priced} municipalities** with a price.",
        income=yours, limit=limit / 1e6, budget=budget, size=size, within=within, priced=priced,
    ))
    if pick.kind == housing.ALL_TYPES:
        st.caption(t("Counted on the cheapest type of home in each municipality; holiday homes count too."))
    st.button(t("Show these municipalities on the map"), on_click=_show_matches, args=(budget, size))

    theme.section(t("If you already own a home here"), "people", "real_estate_agent")
    last = int(market.latest_of(now.latest, pick.kind).year.iloc[0])
    options = list(range(2004, last))
    if "bought" not in st.session_state and "bought" not in st.query_params:
        st.session_state["bought"] = last - 5
    year = st.selectbox(t("Year you bought"), options[::-1], key="bought", bind="query-params",
                        persist_state="session")
    found = None if pick.kind == housing.ALL_TYPES else since(now, pick.area, pick.kind, year)
    if pick.kind == housing.ALL_TYPES:
        st.caption(t("Choose one type to compare with the year you bought."))
    elif found is None:
        st.caption(t("No price is published for {kind} in {name} for that comparison.",
                     kind=kind.lower(), name=name))
    else:
        then, now, general = found
        nominal = (now / then - 1) * 100
        real = (now / then / general - 1) * 100
        with st.container(horizontal=True, key="cards_own"):
            st.metric(t("Per m² in {year}, DKK", year=year), i18n.number(then), border=True)
            st.metric(t("Per m² now, DKK"), i18n.number(now), border=True)
            st.metric(t("Price change"), housing.signed(nominal), border=True)
            st.metric(t("Change after inflation"), housing.signed(real), border=True,
                      help=t("What is left once the general increase in consumer prices is taken out."))
        st.caption(t(
            "The typical price of {kind} sold in {name}, not the value of your own home.",
            kind=kind.lower(), name=name,
        ))
    st.caption(t(
        "An estimate, not an offer of credit or advice. It uses one rate for the whole loan "
        "and leaves out property taxes (see Taxes), insurance and heating. If your debts "
        "come to more than {times} times your yearly income before tax, some loan "
        "types are normally refused. Prices: Finans Danmark. Rates: Danmarks Nationalbank. "
        "Inflation: Statistics Denmark. Fees and limits: Danish law, see Sources.", times=rules.HIGH_DEBT,
    ))
