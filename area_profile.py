"""One area against all the others, in full or for one kind of buyer."""

import html

import pandas as pd
import streamlit as st

import context
import i18n
import see
import theme
from i18n import mark, t


# Who is looking -> (name on the button, the measures that matter most to them).
AUDIENCES = {
    "key": (mark("Key figures"), (
        "income", "unemployment", "municipal_tax", "land_tax", "population_growth", "commute",
        "school_distance", "crime", "burglary", "nature", "sea_flood", "broadband")),
    "all": (mark("Everything"), ()),
    "families": (mark("Families"), (
        "nursery_ratio", "kindergarten_ratio", "class_size", "under_18", "crime", "burglary",
        "road_injuries", "sports", "nature", "gp_distance", "daycare_distance", "school_distance")),
    "commuters": (mark("Commuters"), (
        "commute", "jobs", "unemployment", "income", "municipal_tax", "broadband",
        "road_injuries", "electric_cars")),
    "retiring": (mark("Retiring"), (
        "gp_distance", "nursing_wait", "over_65", "crime", "burglary", "land_tax", "bathing",
        "nature", "sunshine")),
    "green": (mark("Green living"), (
        "nature", "forest", "natura", "bathing", "pm25", "district_heating", "oil_gas_heating",
        "electric_cars", "solar_power", "wind_power")),
    "careful": (mark("Costs and risks"), (
        "land_tax", "municipal_tax", "old_homes", "oil_gas_heating", "district_heating",
        "burglary", "sea_flood", "rain", "population_forecast", "broadband")),
}


# Measures whose headline figure averages several years or covers a different period than a year.
AVERAGED = {"crime", "burglary", "new_homes", "unemployment", "road_injuries"}


def digits(value: float, decimals: int) -> int:
    """A whole number is written whole: 30, never 30.0 or 30.00."""
    return 0 if round(value, decimals) == round(value) else decimals


def text(value, decimals: int) -> str:
    """A figure as written on the page; a missing one is a dash, never 0."""
    if value is None or pd.isna(value):
        return "—"
    return i18n.number(value, digits(value, decimals))


def value(data, code: str, key: str):
    if code not in data.facts.index or key not in data.facts.columns:
        return None
    found = data.facts.at[code, key]
    return None if pd.isna(found) else float(found)


def change(first: float, last: float, unit: str) -> str:
    """How far a figure moved, in the unit a reader would use.

    A share moves in percentage points. Anything else moves in per cent when that is
    meaningful: the first figure is above zero and the figure has at most doubled or halved.
    From a base near zero, or across zero, a per cent is not a size ("-4766%" for a rise from
    -0.1 to 4.6), so the two figures are given in the unit instead.
    """
    if unit.startswith("%"):
        points = round(last - first, 1)
        return t("no change") if points == 0 else t("{points:+.1f} percentage points", points=points)
    percent = (last / first - 1) * 100 if first > 0 else None
    if percent is None or abs(percent) > 100:
        return t("{first} to {last}", first=text(first, 1), last=with_unit(text(last, 1), unit))
    return t("no change") if round(percent) == 0 else i18n.localise(f"{percent:+.0f}%")


def standing_among(mine: float, everyone: list[float]) -> str:
    """Where one municipality's figure comes among all of them, in plain words."""
    lower = sum(v < mine for v in everyone)
    higher = sum(v > mine for v in everyone)
    if not higher or not lower:
        others = len(everyone) - lower - higher - 1  # others with the very same figure
        values = {"count": len(everyone), "others": others}
        if others > 1:
            return t("Joint highest of all {count}, with {others} others" if not higher
                     else "Joint lowest of all {count}, with {others} others", **values)
        if others == 1:
            return t("Joint highest of all {count}, with 1 other" if not higher
                     else "Joint lowest of all {count}, with 1 other", count=len(everyone))
        return t("The highest of all {count}" if not higher else "The lowest of all {count}",
                 count=len(everyone))
    return t("Higher than {lower} of the other {count}", lower=lower, count=len(everyone) - 1)


def chosen(audience: str) -> list:
    """The measures shown to one kind of buyer, what matters most to them first."""
    keys = AUDIENCES[audience][1]
    if not keys:
        return list(context.INDICATORS)
    return [context.BY_KEY[key] for key in keys]


def with_unit(figure: str, unit: str) -> str:
    """A figure and its unit: 30% of homes, 4.2 km (30 % af boligerne, 4,2 km in Danish)."""
    if not unit:
        return figure
    unit = t(unit)
    return f"{figure}{i18n.percent_gap()}{unit}" if unit.startswith("%") else f"{figure} {unit}"


def label(i) -> str:
    """A measure's name in the reader's language."""
    return t(i.label)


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
        # Counted with everyone who shares the figure: 17 places with none are not "5 lowest".
        from_top, from_bottom = int((everyone >= mine).sum()), int((everyone <= mine).sum())
        figure = with_unit(text(mine, i.decimals), i.unit)
        if from_top <= 5:
            found.append((from_top, t("**{label}**: among the 5 highest ({figure})", label=label(i), figure=figure)))
        elif from_bottom <= 5:
            found.append((from_bottom, t("**{label}**: among the 5 lowest ({figure})", label=label(i), figure=figure)))
    return [line for _, line in sorted(found, key=lambda pair: pair[0])][:6]


def trend(i, mine: pd.Series | None, country: pd.Series | None, colour: str) -> str:
    """A small line of the measure since the first year of its history, and what it says in words."""
    if mine is None or len(mine) < 3:
        return ""
    first, last = int(mine.index[0]), int(mine.index[-1])
    moved = change(mine.iloc[0], mine.iloc[-1], i.unit)
    words = t("{first} to {last}, single years: {change}" if i.domain == "climate" or i.key in AVERAGED
              else "{first} to {last}: {change}", first=first, last=last, change=moved)
    if country is not None and {first, last} <= set(country.index):
        words += t(" (Denmark {change})", change=change(country[first], country[last], i.unit))
    line = theme.spark(list(map(int, mine.index)), list(mine), colour, html.escape(f"{label(i)}, {words}"))
    return f'{line}<div class="note">{html.escape(words)}</div>'


def tile(data, i, area: str, other: str | None, history: dict | None = None) -> str:
    colour = theme.colours()
    mine = value(data, area, i.key)
    theirs = value(data, other, i.key) if other else None
    country = value(data, "000", i.key)
    everyone = data.facts.reindex(data.towns)[i.key].dropna().tolist() if i.key in data.facts else []
    notes = []
    if other:
        notes.append(f"{html.escape(data.names[other])}: {text(theirs, i.decimals)}")
    if country is not None and i.key != "population" and area != "000":
        notes.append(t("Denmark: {value}", value=text(country, i.decimals)))
    drawing = ""
    # The country's total would sit far off any scale of single municipalities.
    if everyone and i.key != "population":
        marks = [(v, c) for v, c in ((mine, colour["area"]), (theirs, colour["other"])) if v is not None]
        drawing = theme.strip(
            everyone, marks, country,
            t("lowest {value}", value=text(min(everyone), i.decimals)),
            t("highest {value}", value=text(max(everyone), i.decimals)),
        )
    drawing += trend(i, (history or {}).get((i.key, area)),
                     (history or {}).get((i.key, "000")) if area != "000" else None, colour["area"])
    standing = ""
    if mine is not None and everyone and data.levels[area] == "municipality":
        standing = standing_among(mine, everyone) + ". "
    # A % sign follows the figure directly in English, after a space that does not break in Danish.
    gap = "\u00a0" if i.unit.startswith("%") and i18n.percent_gap() else ""
    return (
        f'<div class="tile" style="--accent:{theme.ACCENTS[i.domain]}">'
        f'<div class="name">{html.escape(label(i))}</div>'
        f'<div class="value">{text(mine, i.decimals)}<span class="unit">{gap}{html.escape(t(i.unit))}</span></div>'
        f'<div class="note">{"<br>".join(notes)}</div>'
        f"{drawing}"
        f'<div class="note">{standing}{html.escape(t(i.help))} ({i18n.period(data.periods.get(i.key, ""))})</div>'
        "</div>"
    )


def draw(data, pick) -> None:
    colour = theme.colours()
    name = data.names[pick.area]
    st.markdown("#### " + t("What it is like in {name}", name=name))
    audience = i18n.choose(
        st.pills, t("Show what matters to"), list(AUDIENCES), names=lambda k: AUDIENCES[k][0],
        default=None if "for" in st.session_state else "key", key="for",
        persist_state="session", required=True,
    ) or "key"
    if data.levels[pick.area] != "municipality":
        st.caption(t(
            "This is a wider area, so some measures are not published for it. Pick a "
            "municipality for the full picture."
        ))
    else:
        notable = stands_out(data, pick.area, audience)
        if notable:
            st.markdown(t("**What stands out**, among the {count} municipalities:", count=len(data.towns))
                        + "\n\n" + "\n".join(f"- {line}" for line in notable))
    legend = f'<span style="--dot:{colour["area"]}">{html.escape(name)}</span>'
    if pick.other:
        legend += f'<span style="--dot:{colour["other"]}">{html.escape(data.names[pick.other])}</span>'
    if pick.area != "000":
        legend += f'<span class="bar">{t("All Denmark")}</span>'
    legend += f'<span style="--dot:rgba(128,128,128,.55)">{t("one tick for each other municipality")}</span>'
    st.markdown(f'<div class="key">{legend}</div>', unsafe_allow_html=True)

    shown = chosen(audience)
    # The yearly figures of this area and of Denmark, for the line on each card.
    kept = data.history[data.history.area_code.isin([pick.area, "000"])]
    years = {key: part.set_index("year").value.sort_index()
             for key, part in kept.groupby(["indicator", "area_code"])}
    # Under Social, Environmental and Economic; for one kind of buyer, their order within each.
    ordered = ([d for _, _, _, domains in see.SIDES.values() for d in domains]
               if audience == "all" else list(dict.fromkeys(i.domain for i in shown)))
    for side in see.SIDES:
        domains = [d for d in ordered if see.side_of(d) == side and any(i.domain == d for i in shown)]
        if not domains:
            continue
        theme.side(side)
        for domain in domains:
            theme.section(t(context.DOMAINS[domain]), domain)
            tiles = "".join(tile(data, i, pick.area, pick.other, years)
                            for i in shown if i.domain == domain)
            st.markdown(f'<div class="tiles">{tiles}</div>', unsafe_allow_html=True)
    st.caption(t(
        "A higher figure is not always better, so read what each measure counts. Figures: Statistics Denmark; "
        "weather from DMI; solar and wind from Energinet (www.energidataservice.dk), per "
        "resident by our calculation; nature, bathing, air and flood figures from Danmarks "
        "Miljøportal, Aarhus University and the state's draft flood maps."
    ))
