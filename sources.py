"""Where every figure comes from, how to read it, and the terms it is used under."""

import datetime as dt

import streamlit as st

import context
import theme

FD_LICENCE = (
    "It is allowed to copy material from the website free of charge - both "
    "electronically and in paper form - provided that Finance Denmark is expressly "
    "stated as source. It is not allowed to change or distort the content."
)
DST_LICENCE = (
    "All statistics on Statistikbanken.dk and the website dst.dk can be used free of "
    "charge commercially as well as non-commercially. It is, however, required to "
    "indicate the source. This corresponds to the license known as Creative Commons, "
    "CC 4.0 BY"
)
NATIONALBANK = ("DNRNURI", "DNRENTM")  # compiled by Danmarks Nationalbank, served by StatBank


def day(text: str) -> str:
    date = dt.date.fromisoformat(text[:10])
    return f"{date.day} {date:%B %Y}"


def link(table: str) -> str:
    return f"[{table}](https://www.statbank.dk/{table.lower()})"


def draw(data, pick) -> None:
    st.markdown("#### Where the figures come from")
    st.markdown(
        "Everything here is official or industry statistics that is free to use. Thank you to:\n\n"
        "- **[Finans Danmark](https://finansdanmark.dk)**, the Danish banking and mortgage "
        "association: sale prices, sales and days on the market.\n"
        "- **[Statistics Denmark](https://www.dst.dk/en)**: the official price index and "
        "everything about people, income, taxes, safety, schools, land and consumer prices.\n"
        "- **[Danmarks Nationalbank](https://www.nationalbanken.dk/en)**: mortgage rates and "
        "its own interest rate.\n"
        "- **[geoBoundaries](https://www.geoboundaries.org)** and Wikimedia Commons: the "
        "outlines on the map (public domain)."
    )

    theme.section("Prices", "money", "🏠")
    st.markdown(
        "| What | Publisher and table | Last released |\n|:---|:---|:---|\n"
        "| Price per m², sales, days on market | Finans Danmark, "
        f"[BM010, BM020, BM030](https://rkr.statbank.dk/statbank5a) | {day(data.released)} |\n"
        f"| Price index and average price | Statistics Denmark, {link('EJ56')}, {link('EJEN77')} "
        f"| {day(data.updated)} |"
    )
    for domain, title in context.DOMAINS.items():
        theme.section(title, domain)
        rows = ["| What | Table | Period |", "|:---|:---|:---|"]
        rows += [f"| {i.label} | {link(i.table)} | {data.periods.get(i.key, '—')} |"
                 for i in context.INDICATORS if i.domain == domain]
        st.markdown("\n".join(rows))
    theme.section("Economy", "money", "🏦")
    rows = ["| What | Publisher and table | Up to |", "|:---|:---|:---|"]
    for key, (label, table, *_) in context.SERIES.items():
        publisher = "Danmarks Nationalbank" if table in NATIONALBANK else "Statistics Denmark"
        month = data.economy.month[data.economy.series == key].max()
        rows.append(f"| {label} | {publisher}, {link(table)} | {month} |")
    st.markdown("\n".join(rows))

    theme.section("Reading the figures", "daily", "🔎")
    st.markdown(
        "- Prices are from completed sales, not asking prices.\n"
        "- No price per square metre is published where a municipality had too few sales in "
        "a quarter. A figure resting on few sales can jump.\n"
        "- A price per square metre also moves with which homes were sold.\n"
        "- The latest four quarters are preliminary and can change. Statistics Denmark says "
        "preliminary average prices are underestimated, and finds no significant bias in the "
        "preliminary index.\n"
        "- Figures about an area describe everyone in it, not your street.\n"
        "- These are averages of many sales and say nothing about one home. The public "
        "valuation of an address is on "
        "[Vurderingsportalen](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/); "
        "it is not a sale price."
    )
    st.markdown(
        "**Not covered here, and worth checking for a particular address:** flood risk "
        "([Klimatilpasning](https://klimatilpasning.dk)), noise, planned building near by, "
        "school quality, public transport, and the condition of the home itself."
    )
    st.markdown(
        "| Here | Finans Danmark | Statistics Denmark |\n|:---|:---|:---|\n"
        "| Houses | Detached and terraced houses | One-family houses |\n"
        "| Flats | Owner-occupied flats | Owner-occupied flats |\n"
        "| Holiday homes | Holiday homes | Weekend cottages |"
    )
    st.markdown(
        "**Funen** is the province of Fyn, with Langeland and Ærø. "
        "**Greater Copenhagen** here means City of Copenhagen, Copenhagen environs and North "
        "Zealand, without Bornholm. **Zealand** means Region Zealand, including Lolland, "
        "Falster and Møn, but not Copenhagen or North Zealand. **Capital Region** is Greater "
        "Copenhagen plus Bornholm and Christiansø."
    )
    with st.expander("Municipalities in each area"):
        for row in data.areas[data.areas.area_code != "000"].itertuples():
            st.markdown(f"**{row.area_name}:** {row.municipalities}")

    theme.section("Updates and terms", "nature", "🔄")
    st.markdown(
        "The publishers are checked every day and the page is updated when they release "
        "something new." + (f" The last update revised {data.revised:,} earlier figures." if data.revised else "")
    )
    st.markdown(
        f"**Finans Danmark's** terms for its website: “{FD_LICENCE}” "
        "([source](https://finansdanmark.dk/en/disclaimer/))."
    )
    st.markdown(
        f"**Statistics Denmark's** licence: “{DST_LICENCE}” "
        "([source](https://www.dst.dk/en/presse/kildeangivelse))."
    )
    st.markdown(
        "The selection, the comparisons, the changes over time, the mortgage estimate and "
        "the inflation adjustment are our own calculations. Nothing here is financial advice."
    )
