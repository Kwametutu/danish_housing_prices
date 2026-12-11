"""One area against all the others, in full or for one kind of buyer."""

import html

import pandas as pd
import streamlit as st

import context
import theme


# Who is looking -> (name on the button, the measures that matter most to them).
AUDIENCES = {
    "all": ("Everything", ()),
    "families": ("Families", (
        "nursery_ratio", "kindergarten_ratio", "class_size", "under_18", "crime", "burglary",
        "road_injuries", "sports", "nature", "gp_distance")),
    "commuters": ("Commuters", (
        "commute", "jobs", "unemployment", "income", "municipal_tax", "broadband",
        "road_injuries", "electric_cars")),
    "retiring": ("Retiring", (
        "gp_distance", "nursing_wait", "over_65", "crime", "burglary", "land_tax", "bathing",
        "nature", "sunshine")),
    "green": ("Green living", (
        "nature", "forest", "natura", "bathing", "pm25", "district_heating", "oil_gas_heating",
        "electric_cars", "solar_power", "wind_power")),
    "careful": ("Costs and risks", (
        "land_tax", "municipal_tax", "old_homes", "oil_gas_heating", "district_heating",
        "burglary", "sea_flood", "rain", "population_forecast", "broadband")),
}


def text(value, decimals: int) -> str:
    """A figure as written on the page; a missing one is a dash, never 0."""
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}"


def value(data, code: str, key: str):
    if code not in data.facts.index or key not in data.facts.columns:
        return None
    found = data.facts.at[code, key]
    return None if pd.isna(found) else float(found)


def standing_among(mine: float, everyone: list[float]) -> str:
    """Where one municipality's figure comes among all of them, in plain words."""
    lower = sum(v < mine for v in everyone)
    higher = sum(v > mine for v in everyone)
    if not higher:
        return f"The highest of all {len(everyone)}"
    if not lower:
        return f"The lowest of all {len(everyone)}"
    return f"Higher than {lower} of the other {len(everyone) - 1}"


def chosen(audience: str) -> list:
    """The measures shown to one kind of buyer, in the page's usual order."""
    keys = AUDIENCES[audience][1]
    return [i for i in context.INDICATORS if not keys or i.key in keys]


def stands_out(data, code: str, audience: str = "all") -> list[str]:
    """Measures where the area is among the five highest or five lowest municipalities."""
    found = []
    for i in chosen(audience):
        mine = value(data, code, i.key)
        everyone = data.facts.reindex(data.towns)[i.key].dropna() if i.key in data.facts else []
        # A count of residents says how big a place is, not what it is like.
        # Fine particles differ too little for a rank among them to mean anything.
        if mine is None or len(everyone) < 20 or i.key in ("population", "pm25"):
            continue
        higher, lower = int((everyone > mine).sum()), int((everyone < mine).sum())
        if higher < 5:
            found.append((higher, f"**{i.label}**: among the 5 highest ({text(mine, i.decimals)})"))
        elif lower < 5:
            found.append((lower, f"**{i.label}**: among the 5 lowest ({text(mine, i.decimals)})"))
    return [line for _, line in sorted(found, key=lambda pair: pair[0])][:6]


def tile(data, i, area: str, other: str | None) -> str:
    colour = theme.colours()
    mine = value(data, area, i.key)
    theirs = value(data, other, i.key) if other else None
    country = value(data, "000", i.key)
    everyone = data.facts.reindex(data.towns)[i.key].dropna().tolist() if i.key in data.facts else []
    notes = []
    if other:
        notes.append(f"{html.escape(data.names[other])}: {text(theirs, i.decimals)}")
    if country is not None and i.key != "population":
        notes.append(f"Denmark: {text(country, i.decimals)}")
    drawing = ""
    # The country's total would sit far off any scale of single municipalities.
    if everyone and i.key != "population":
        marks = [(v, c) for v, c in ((mine, colour["area"]), (theirs, colour["other"])) if v is not None]
        drawing = theme.strip(
            everyone, marks, country,
            f"lowest {text(min(everyone), i.decimals)}", f"highest {text(max(everyone), i.decimals)}",
        )
    standing = ""
    if mine is not None and everyone and data.levels[area] == "municipality":
        standing = standing_among(mine, everyone) + ". "
    return (
        f'<div class="tile" style="--accent:{theme.ACCENTS[i.domain]}">'
        f'<div class="name">{html.escape(i.label)}</div>'
        f'<div class="value">{text(mine, i.decimals)}<span class="unit">{html.escape(i.unit)}</span></div>'
        f'<div class="note">{" · ".join(notes)}</div>'
        f"{drawing}"
        f'<div class="note">{standing}{html.escape(i.help)} ({data.periods.get(i.key, "")})</div>'
        "</div>"
    )


def draw(data, pick) -> None:
    colour = theme.colours()
    name = data.names[pick.area]
    st.markdown(f"#### What it is like in {name}")
    audience = st.pills(
        "Show what matters to", list(AUDIENCES), format_func=lambda k: AUDIENCES[k][0],
        default=None if "for" in st.session_state else "all", key="for", bind="query-params",
        persist_state="session",
    ) or "all"
    if data.levels[pick.area] != "municipality":
        st.caption(
            "This is a wider area, so some measures are not published for it. Pick a "
            "municipality for the full picture."
        )
    else:
        notable = stands_out(data, pick.area, audience)
        if notable:
            st.markdown(f"**What stands out**, among the {len(data.towns)} municipalities:\n\n"
                        + "\n".join(f"- {line}" for line in notable))
    legend = f'<span style="--dot:{colour["area"]}">{html.escape(name)}</span>'
    if pick.other:
        legend += f'<span style="--dot:{colour["other"]}">{html.escape(data.names[pick.other])}</span>'
    legend += '<span class="bar">All Denmark</span><span style="--dot:rgba(128,128,128,.55)">each other municipality: a tick</span>'
    st.markdown(f'<div class="key">{legend}</div>', unsafe_allow_html=True)

    shown = chosen(audience)
    for domain, title in context.DOMAINS.items():
        here = [i for i in shown if i.domain == domain]
        if not here:
            continue
        theme.section(title, domain)
        tiles = "".join(tile(data, i, pick.area, pick.other) for i in here)
        st.markdown(f'<div class="tiles">{tiles}</div>', unsafe_allow_html=True)
    st.caption(
        "High is not always good: read what each measure counts. Figures: Statistics Denmark; "
        "weather from DMI; solar and wind from Energinet (www.energidataservice.dk), per "
        "resident by our calculation; nature, bathing, air and flood figures from Danmarks "
        "Miljøportal, Aarhus University and the state's draft flood maps."
    )
