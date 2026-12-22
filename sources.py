"""Where every figure comes from, how to read it, and the terms it is used under."""

import datetime as dt

import streamlit as st

import checks
import climate
import context
import i18n
import rules
import theme
from i18n import mark, t

FD_LICENCE = (
    "It is allowed to copy material from the website free of charge - both "
    "electronically and in paper form - provided that Finance Denmark is expressly "
    "stated as source. It is not allowed to change or distort the content."
)
FD_QUESTIONS = (
    "https://finansdanmark.dk/tal-og-data/boligstatistik/boligmarkedsstatistikken/"
    "spoergsmaal-og-svar-om-boligmarkedsstatistikken/"
)
DST_LICENCE = (
    "All statistics on Statistikbanken.dk and the website dst.dk can be used free of "
    "charge commercially as well as non-commercially. It is, however, required to "
    "indicate the source. This corresponds to the license known as Creative Commons, "
    "CC 4.0 BY"
)
NATIONALBANK = ("DNRNURI", "DNRENTM")
# How often a source releases, as the checks name it -> as the page says it.
RHYTHMS = {"quarterly": mark("quarterly"), "monthly": mark("monthly"), "yearly": mark("yearly")}  # compiled by Danmarks Nationalbank, served by StatBank


def day(text: str) -> str:
    return i18n.day(text)


def link(table: str) -> str:
    if table in context.OTHER_SOURCES:
        name, url = context.OTHER_SOURCES[table]
        return f"[{t(name)}]({url})"
    return f"[{table}](https://www.statbank.dk/{table.lower()})"


def released_words(source: str, released: str) -> str:
    """DMI has no release day: what counts is the last full year of weather."""
    if source == "DMI":
        return t("Full years to {year}", year=released[:4])
    return day(released)


def freshness(releases: dict, today: dt.date) -> str:
    """When each source last released, and whether it is late."""
    late = {name for name, _ in checks.overdue(releases, today)}
    rows = [t("| Source | Releases | Last release | |"), "|:---|:---|:---|:---|"]
    for source, rhythm in checks.RHYTHM.items():
        released = checks.released_on(releases, source)
        if not released:
            continue
        name = t("Finans Danmark prices") if source == "finans_danmark" else link(source)
        often = t("now and then") if rhythm == "irregular" else t(RHYTHMS[rhythm])
        state = "**" + t("Late") + "**" if source in late else t("Up to date")
        rows.append(f"| {name} | {often} | {released_words(source, released)} | {state} |")
    return "\n".join(rows)


def draw(data, pick) -> None:
    st.markdown("#### " + t("Where the figures come from"))
    st.markdown(t(
        "All figures here come from official or industry statistics that are free to use. Thanks to:\n\n"
        "- **[Finans Danmark](https://finansdanmark.dk)**, the Danish banking and mortgage "
        "association: sale prices, sales and days on the market.\n"
        "- **[Statistics Denmark](https://www.dst.dk/en)**: the official price index and "
        "everything about people, income, taxes, safety, schools, land and consumer prices, and its five kinds "
        "of municipality (Kommunegrupper).\n"
        "- **[Danmarks Nationalbank](https://www.nationalbanken.dk/en)**: mortgage rates and "
        "its own interest rate.\n"
        "- **[Danmarks Miljøportal](https://arealdata.miljoeportal.dk)**: Natura 2000, "
        "conservation areas and bathing water (CC0). Indeholder data, som benyttes i henhold "
        "til vilkår for brug af danske offentlige data.\n"
        "- **Aarhus University, DCE**: fine particles in the air (CC BY 4.0).\n"
        "- **[DMI](https://www.dmi.dk/frie-data)**, the Danish Meteorological Institute: the "
        "temperature and rain since 1992, sunshine and frost since 2011, and the Climate Atlas of what lies ahead (CC BY 4.0).\n"
        "- **[Energinet](https://www.energidataservice.dk)**: solar and wind capacity. "
        "Source: Energinet ([www.energidataservice.dk](https://www.energidataservice.dk)), CC BY 4.0; we divide it by residents.\n"
        "- **[KL, Klimaregnskabet](https://klimaregnskabet.dk)**: the municipalities' climate accounts "
        "(CC BY 4.0); we divide their totals by residents.\n"
        "- **[Climate TRACE](https://climatetrace.org)**: estimated greenhouse gas emissions by municipality "
        "(CC BY 4.0); we divide them by residents.\n"
        "- **[Klimadatastyrelsen](https://www.plandata.dk/vejledning-til-kommuneplaner/klimatilpasning)**: "
        "the state's draft sea-flood maps (CC BY 4.0).\n"
        "- **[OpenStreetMap contributors](https://www.openstreetmap.org/copyright)**: municipal "
        "borders, the addresses and the day-care and school sites behind the distances "
        "to them, the railway, S-tog, metro and light-rail lines and stations, and the forest, heath, "
        "lakes and beaches (ODbL). "
        "The background maps are by CARTO and OpenFreeMap.\n"
        "- **[Overture Maps Foundation](https://docs.overturemaps.org/guides/places/)**: day-care places "
        "that the map lacks, added to the distances to day care (CDLA Permissive 2.0 and Apache 2.0)."
    ))

    theme.section(t("Prices"), "money", "home")
    st.markdown(
        t("| What | Publisher and table | Last released |") + "\n|:---|:---|:---|\n"
        + t("| Price per m², sales, days on market | Finans Danmark, Boligmarkedsstatistikken, "
            "[BM010, BM020, BM030](https://rkr.statbank.dk/statbank5a) | {day} |", day=day(data.released)) + "\n"
        + t("| Price per m² and sales by postcode | Finans Danmark, Boligmarkedsstatistikken, "
            "[BM011, BM021](https://rkr.statbank.dk/statbank5a) | {day} |", day=day(data.released)) + "\n"
        + t("| Which municipality a postcode lies in | Statistics Denmark, {table} | {day} |",
            table=link("POSTNR2"), day=day(data.releases["table_updated"]["POSTNR2"])) + "\n"
        + t("| Price index and average price | Statistics Denmark, {first}, {second} | {day} |",
            first=link("EJ56"), second=link("EJEN77"), day=day(data.updated))
    )
    for domain, title in context.DOMAINS.items():
        theme.section(t(title), domain)
        rows = [t("| What | Table | Period |"), "|:---|:---|:---|"]
        rows += [f"| {t(i.label)} | {link(i.table)} | {i18n.period(data.periods.get(i.key, '—'))} |"
                 for i in context.INDICATORS if i.domain == domain]
        st.markdown("\n".join(rows))
    theme.section(t("The climate ahead"), "climate", "timeline")
    st.markdown(
        t("| What | Source | Version |") + "\n|:---|:---|:---|\n"
        + t("| Temperature, rain, cloudbursts, heatwaves and frost to 2100 | "
            "[DMI's Klimaatlas](https://doi.org/10.5281/zenodo.17491764) | {version}, retrieved {day} |",
            version=climate.VERSION, day=i18n.day(climate.RETRIEVED))
    )
    theme.section(t("Economy"), "money", "account_balance")
    rows = [t("| What | Publisher and table | Up to |"), "|:---|:---|:---|"]
    for key, (label, table, *_) in context.SERIES.items():
        publisher = "Danmarks Nationalbank" if table in NATIONALBANK else t("Statistics Denmark")
        month = data.economy.month[data.economy.series == key].max()
        rows.append(f"| {t(label)} | {publisher}, {link(table)} | {month} |")
    st.markdown("\n".join(rows))

    theme.section(t("Taxes, fees and rights"), "homes", "balance")
    st.markdown(
        t("| What | Source |") + "\n|:---|:---|\n"
        + t("| Tax rates by municipality since 2007 | Statistics Denmark, {table} |", table=link("PSKAT")) + "\n"
        + "\n".join(f"| {t(what)} | [{t(name)}]({url}) |" for what, (name, url) in rules.SOURCES.items())
    )
    st.caption(t("The legal figures were read in the originals on {day}.", day=i18n.day(rules.CHECKED)))

    theme.section(t("How up to date the figures are"), "nature", "update")
    st.markdown(freshness(data.releases, dt.date.today()))
    st.markdown(
        t("The publishers' websites are checked three times a day, and only newly released figures "
          "are fetched.") + (t(" The last update revised {count:,} earlier figures.", count=data.revised)
                            if data.revised else "")
    )

    theme.section(t("Reading the figures"), "daily", "search")
    st.markdown(t(
        "- Prices are from completed sales, not asking prices.\n"
        "- No price per square metre is published where a municipality had too few sales in "
        "a quarter. A price based on few sales can change sharply.\n"
        "- A price per square metre also moves with which homes were sold.\n"
        "- The latest four quarters are preliminary and can change. Statistics Denmark says "
        "preliminary average prices are underestimated, and finds no significant bias in the "
        "preliminary index.\n"
        "- Figures for an area describe the area as a whole, not one street.\n"
        "- These are averages of many sales and say little about one home. The public "
        "valuation of an address is on "
        "[Vurderingsportalen](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/); "
        "it is not a sale price."
    ))
    st.markdown(t(
        "**Not covered here, and worth checking for a particular address:** whether that "
        "home can flood, also from rain and groundwater "
        "([Klimatilpasning](https://klimatilpasning.dk)), noise, soil pollution, planned "
        "building nearby, school results, public transport, and the condition of the home."
    ))
    st.markdown(t(
        "| Here | Finans Danmark | Statistics Denmark |\n|:---|:---|:---|\n"
        "| Houses | Detached and terraced houses | One-family houses |\n"
        "| Flats | Owner-occupied flats | Flats (in a block of flats); multi-dwelling houses in the home stock |\n"
        "| Holiday homes | Holiday homes | Weekend cottages |"
    ))
    st.markdown(t(
        "**Funen** is the province of Fyn, with Langeland and Ærø. The four parts of "
        "**Jutland** (south, east, west and north) are Statistics Denmark's provinces. "
        "**Greater Copenhagen** here means City of Copenhagen, Copenhagen environs and North "
        "Zealand, without Bornholm. **Zealand** means Region Zealand, including Lolland, "
        "Falster and Møn, but not Copenhagen or North Zealand. **Capital Region** is Greater "
        "Copenhagen plus Bornholm and Christiansø."
    ))
    with st.expander(t("Municipalities in each area")):
        for row in data.areas[data.areas.area_code != "000"].itertuples():
            st.markdown(f"**{i18n.translated(row.area_name)}:** {row.municipalities}")

    theme.section(t("Terms of use"), "money", "description")
    st.markdown(t(
        "**Finans Danmark's** terms for its website: “{licence}” "
        "([source](https://finansdanmark.dk/en/disclaimer/)). Its questions and answers on the "
        "housing statistics add that you may quote them, naming “Boligmarkedsstatistikken” as "
        "the source ([question 20, in Danish]({questions})).", licence=FD_LICENCE, questions=FD_QUESTIONS,
    ))
    st.markdown(t(
        "**Statistics Denmark's** licence: “{licence}” "
        "([source](https://www.dst.dk/en/presse/kildeangivelse)).", licence=DST_LICENCE,
    ))
    st.markdown(t(
        "The selection, the comparisons, the changes over time, the mortgage estimate and "
        "the inflation adjustment are our own calculations. Nothing here is financial advice."
    ))
