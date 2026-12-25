"""Before you buy: what to get, what to sort out, your rights, and checks on one address."""

import streamlit as st

import rules
import theme
import i18n
from i18n import mark, t

# Steps to tick off: group -> [(key, short name, what it means)]
STEPS = {
    mark("Get these from the seller"): [
        ("condition", mark("Condition report (tilstandsrapport)"),
         mark("A surveyor's report on the condition of the building. It must be less than 6 months old when you receive it.")),
        ("electrical", mark("Electrical report (elinstallationsrapport)"),
         mark("The state of the wiring. Less than 1 year old.")),
        ("insurance", mark("Offer of change-of-ownership insurance (ejerskifteforsikring)"),
         mark("Covers hidden defects. The seller must promise to pay at least half the premium. "
         "With this and the two reports, the seller is normally no longer liable for such defects.")),
        ("energy", mark("Energy label (energimærke)"),
         mark("Shows how costly the home is to heat. Not needed for holiday homes.")),
        ("association", mark("Flats: the owners' association's accounts and minutes"),
         mark("Its debts and planned repairs can raise what you pay every month.")),
    ],
    mark("Sort out the money"): [
        ("approval", mark("A loan approval from your bank"),
         mark("Know your limit before you bid. Lenders normally want {share}% of the price from you.")),
        ("fees", mark("Cash for the fees"),
         mark("Registering the deed and the loan has fees, payable at the purchase. See Affordability.")),
        ("taxes", mark("The property taxes you will pay, not the seller's"),
         mark("A seller who bought before 2024 may have a tax rebate. It does not pass to you.")),
        ("preliminary", mark("Check whether the public valuation is preliminary"),
         mark("If so, the tax bill can be corrected later, up or down.")),
        ("tax_loan", mark("Check whether the seller has a property tax loan (indefrysningslån)"),
         mark("Ask your adviser to make sure it is settled as part of the sale.")),
    ],
    mark("Before you sign"): [
        ("adviser", mark("Your own lawyer or adviser has read the contract"),
         mark("The estate agent works for the seller.")),
        ("reservation", mark("Your offer says what it depends on"),
         mark("An offer is binding. Make it depend on your adviser's and bank's approval.")),
    ],
}

# Checks on one address: question -> [(name of the free tool, address)]
LOOK_UP = [
    (mark("Public valuation"),
     [(mark("Valuation portal"), "https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/")]),
    (mark("Size, age, roof and heating as registered"), [(mark("BBR"), "https://bbr.dk/se-bbr-oplysninger")]),
    (mark("Owner, mortgages and rights others hold over it"),
     [(mark("Land register"), "https://www.tinglysning.dk/")]),
    (mark("Planned building nearby"), [(mark("Plans map"), "https://kort.plandata.dk/spatialmap")]),
    (mark("Flood risk"), [(mark("Climate screening"), "https://kamp.klimatilpasning.dk/"),
                       (mark("Flood risk areas"), "https://oversvommelse.kyst.dk/")]),
    (mark("Noise (major roads, railways and cities only)"),
     [(mark("Noise map"), "https://miljoegis.mim.dk/spatialmap?profile=noise")]),
    (mark("Soil pollution (land not on the map can be polluted too)"),
     [(mark("Environment portal"), "https://danmarksarealinformation.miljoeportal.dk/")]),
    (mark("Broadband and mobile signal"), [(mark("Tjek dit net"), "https://tjekditnet.dk/")]),
    (mark("Quality of the drinking water"),
     [(mark("borger.dk"), "https://www.borger.dk/miljoe-og-energi/Drikkevand-og-vandforbrug")]),
    (mark("Journey time to work"), [(mark("Journey planner"), "https://www.rejseplanen.dk/")]),
    (mark("Results of the local schools"),
     [(mark("School statistics"), "https://uddannelsesstatistik.dk/pages/topics/13.aspx")]),
]

# Where homes for sale are listed: (name, address, kind, what it shows). Checked to answer on 16 Dec 2026.
SEARCH = [
    ("Boligsiden", "https://www.boligsiden.dk/", mark("Portal"),
     mark("Homes from most estate agents, with houses, flats, holiday homes and plots")),
    ("Boliga", "https://www.boliga.dk/", mark("Portal"),
     mark("Homes for sale and earlier sale prices; a saved search (boligagent) tells you of new matches")),
    ("home", "https://www.home.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
    ("danbolig", "https://danbolig.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
    ("EDC", "https://www.edc.dk/", mark("Agent chain"),
     mark("The largest chain, with about 230 offices; the homes its own offices sell")),
    ("Nybolig", "https://www.nybolig.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
    ("Estate", "https://www.estate.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
    ("LokalBolig", "https://www.lokalbolig.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
    ("RealMæglerne", "https://www.realmaeglerne.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
    ("RobinHus", "https://www.robinhus.dk/", mark("Agent chain"), mark("The homes its own offices sell")),
]

RIGHTS = mark(
    "- **You can change your mind** within {days} working days of the deal, in writing.\n- **Changing your "
    "mind costs {fee:.0%} of the price**, paid to the seller within the same days. You pay nothing if the "
    "seller is a builder or dealer selling as their business.\n- **An offer is binding**, so do not bid on two "
    "homes at once."
)


def meaning(text: str) -> str:
    """What a step means, in the reader's language, with the figures set by law put in."""
    return t(text, share=rules.MIN_DOWN_PAYMENT) if "{share}" in text else t(text)


def keys() -> list[str]:
    return [f"done_{key}" for steps in STEPS.values() for key, _, _ in steps]


def as_text(done: set[str]) -> str:
    """The checklist as a plain file to keep or send to whoever you are buying with."""
    lines = [t("Before you buy a home"), ""]
    for group, steps in STEPS.items():
        lines.append(t(group))
        for key, name, what in steps:
            lines.append(f"  [{'x' if f'done_{key}' in done else ' '}] {t(name)}")
            lines.append(f"      {meaning(what)}")
        lines.append("")
    lines.append(t("Where to search for a home"))
    lines.extend(f"  {name}: {url}" for name, url, _, _ in SEARCH)
    lines.append("")
    lines.append(t("Check the address"))
    for question, tools in LOOK_UP:
        lines.append(f"  [ ] {t(question)}")
        lines.extend(f"      {t(name)}: {url}" for name, url in tools)
    return "\n".join(lines) + "\n"


def draw(data, pick) -> None:
    st.markdown("#### " + t("Your checklist before you buy"))
    done = {key for key in keys() if st.session_state.get(key)}
    st.progress(len(done) / len(keys()), text=t("{done} of {total} done", done=len(done), total=len(keys())))

    domains = ("homes", "money", "people")
    icons = ("description", "credit_card", "draw")
    for (group, steps), domain, icon in zip(STEPS.items(), domains, icons):
        theme.section(t(group), domain, icon)
        for key, name, what in steps:
            st.checkbox(t(name), key=f"done_{key}", persist_state="session")
            st.caption(meaning(what))

    theme.section(t("Where to search for a home"), "homes", "search")
    st.markdown(
        t("A portal gathers the homes of many agents; an agent chain shows only what its own offices sell, so "
          "no one site lists every home. Where a site offers a saved search, use it on a portal and on the "
          "chains in your area, to be told when a new home matches.")
        + "\n\n" + t("| Site | Kind | What it shows |") + "\n|:---|:---|:---|\n"
        + "\n".join(f"| [{name}]({url}) | {t(kind)} | {t(what)} |" for name, url, kind, what in SEARCH)
    )

    theme.section(t("Your rights"), "daily", "gavel")
    st.markdown(t(RIGHTS, days=rules.WITHDRAWAL_DAYS, fee=rules.WITHDRAWAL_FEE))

    theme.section(t("Check the address itself"), "nature", "search")
    st.markdown(
        t("The figures on this site describe whole municipalities. These free public tools describe one home:")
        + "\n\n" + t("| Question | Where to look |") + "\n|:---|:---|\n"
        + "\n".join(
            f"| {t(question)} | {', '.join(f'[{t(name)}]({url})' for name, url in tools)} |"
            for question, tools in LOOK_UP
        )
    )
    st.download_button(
        t("Save this checklist"), as_text(done), file_name=t("home_buying_checklist.txt"),
        mime="text/plain", on_click="ignore",
    )
    st.caption(t(
        "General information, not legal advice. Checked against the law on {checked}; "
        "sources are listed under Sources.", checked=i18n.day(rules.CHECKED),
    ))
