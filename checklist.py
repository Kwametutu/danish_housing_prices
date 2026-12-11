"""Before you buy: what to get, what to sort out, your rights, and checks on one address."""

import streamlit as st

import rules
import theme

# Steps to tick off: group -> [(key, short name, what it means)]
STEPS = {
    "Get these from the seller": [
        ("condition", "Condition report (tilstandsrapport)",
         "A surveyor's report on the condition of the building. It must be less than 6 months old when you receive it."),
        ("electrical", "Electrical report (elinstallationsrapport)",
         "The state of the wiring. Less than 1 year old."),
        ("insurance", "Offer of change-of-ownership insurance (ejerskifteforsikring)",
         "Covers hidden defects. The seller must promise to pay at least half the premium. "
         "With this and the two reports, the seller is normally no longer liable for such defects."),
        ("energy", "Energy label (energimærke)",
         "Shows how costly the home is to heat. Not needed for holiday homes."),
        ("association", "Flats: the owners' association's accounts and minutes",
         "Its debts and planned repairs can raise what you pay every month."),
    ],
    "Sort out the money": [
        ("approval", "A loan approval from your bank",
         f"Know your limit before you bid. Lenders normally want {rules.MIN_DOWN_PAYMENT}% of "
         "the price from you."),
        ("fees", "Cash for the fees",
         "Registering the deed and the loan has fees, payable at the purchase. See Affordability."),
        ("taxes", "The property taxes you will pay, not the seller's",
         "A seller who bought before 2024 may have a tax rebate. It does not pass to you."),
        ("preliminary", "Check whether the public valuation is preliminary",
         "If so, the tax bill can be corrected later, up or down."),
        ("tax_loan", "Check whether the seller has a property tax loan (indefrysningslån)",
         "Ask your adviser to make sure it is settled as part of the sale."),
    ],
    "Before you sign": [
        ("adviser", "Your own lawyer or adviser has read the contract",
         "The estate agent works for the seller."),
        ("reservation", "Your offer says what it depends on",
         "An offer is binding. Make it depend on your adviser's and bank's approval."),
    ],
}

# Checks on one address: question -> [(name of the free tool, address)]
LOOK_UP = [
    ("Public valuation",
     [("Valuation portal", "https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/")]),
    ("Size, age, roof and heating as registered", [("BBR", "https://bbr.dk/se-bbr-oplysninger")]),
    ("Owner, mortgages and rights others hold over it",
     [("Land register", "https://www.tinglysning.dk/")]),
    ("Planned building nearby", [("Plans map", "https://kort.plandata.dk/spatialmap")]),
    ("Flood risk", [("Climate screening", "https://kamp.klimatilpasning.dk/"),
                       ("Flood risk areas", "https://oversvommelse.kyst.dk/")]),
    ("Noise (major roads, railways and cities only)",
     [("Noise map", "https://miljoegis.mim.dk/spatialmap?profile=noise")]),
    ("Soil pollution (land not on the map can be polluted too)",
     [("Environment portal", "https://danmarksarealinformation.miljoeportal.dk/")]),
    ("Broadband and mobile signal", [("Tjek dit net", "https://tjekditnet.dk/")]),
    ("Quality of the drinking water",
     [("borger.dk", "https://www.borger.dk/miljoe-og-energi/Drikkevand-og-vandforbrug")]),
    ("Journey time to work", [("Journey planner", "https://www.rejseplanen.dk/")]),
    ("Results of the local schools",
     [("School statistics", "https://uddannelsesstatistik.dk/pages/topics/13.aspx")]),
]

RIGHTS = (
    f"- **You can change your mind** within {rules.WITHDRAWAL_DAYS} working days of the deal, "
    "in writing.\n"
    f"- **It costs {rules.WITHDRAWAL_FEE:.0%} of the price**, paid to the seller within the same "
    "days. You pay nothing if the seller is a builder or dealer selling as their business.\n"
    "- **An offer is binding**, so do not bid on two homes at once."
)


def keys() -> list[str]:
    return [f"done_{key}" for steps in STEPS.values() for key, _, _ in steps]


def as_text(done: set[str]) -> str:
    """The checklist as a plain file to keep or send to whoever you are buying with."""
    lines = ["Before you buy a home", ""]
    for group, steps in STEPS.items():
        lines.append(group)
        for key, name, meaning in steps:
            lines.append(f"  [{'x' if f'done_{key}' in done else ' '}] {name}")
            lines.append(f"      {meaning}")
        lines.append("")
    lines.append("Check the address")
    for question, tools in LOOK_UP:
        lines.append(f"  [ ] {question}")
        lines.extend(f"      {name}: {url}" for name, url in tools)
    return "\n".join(lines) + "\n"


def draw(data, pick) -> None:
    st.markdown("#### Your checklist before you buy")
    done = {key for key in keys() if st.session_state.get(key)}
    st.progress(len(done) / len(keys()), text=f"{len(done)} of {len(keys())} done")

    domains = ("homes", "money", "people")
    icons = ("description", "credit_card", "draw")
    for (group, steps), domain, icon in zip(STEPS.items(), domains, icons):
        theme.section(group, domain, icon)
        for key, name, meaning in steps:
            st.checkbox(name, key=f"done_{key}", persist_state="session")
            st.caption(meaning)

    theme.section("Your rights", "daily", "gavel")
    st.markdown(RIGHTS)

    theme.section("Check the address itself", "nature", "search")
    st.markdown(
        "The figures on this site describe whole municipalities. These free public tools "
        "describe one home:\n\n"
        "| Question | Where to look |\n|:---|:---|\n"
        + "\n".join(
            f"| {question} | {', '.join(f'[{name}]({url})' for name, url in tools)} |"
            for question, tools in LOOK_UP
        )
    )
    st.download_button(
        "Save this checklist", as_text(done), file_name="home_buying_checklist.txt",
        mime="text/plain", on_click="ignore",
    )
    st.caption(
        f"General information, not legal advice. Checked against the law on {rules.CHECKED}; "
        "sources are listed under Sources."
    )
