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
        "nursery_ratio", "kindergarten_ratio", "class_size", "under_18", "birth_rate", "fertility",
        "crime", "burglary", "road_injuries", "sports", "nature", "gp_distance", "daycare_distance",
        "school_distance")),
    "commuters": (mark("Commuters"), (
        "commute", "jobs", "unemployment", "income", "municipal_tax", "broadband",
        "road_injuries", "electric_cars")),
    "retiring": (mark("Retiring"), (
        "gp_distance", "nursing_wait", "over_65", "life_expectancy", "crime", "burglary", "land_tax", "bathing",
        "nature", "sunshine")),
    "green": (mark("Green living"), (
        "nature", "forest", "natura", "bathing", "pm25", "district_heating", "oil_gas_heating",
        "electric_cars", "solar_power", "wind_power", "heat_pumps", "protected_nature", "sealed_land",
        "green_per_resident", "no2", "n_deposition")),
    "health": (mark("Health"), (
        "life_expectancy", "premature_deaths", "death_rate", "gp_distance", "nursing_wait", "road_injuries",
        "over_65", "birth_rate", "fertility", "relative_poverty", "neet")),
    "equality": (mark("Equality"), (
        "gender_employment_gap", "gender_income_gap", "women_elected", "relative_poverty", "cash_benefit_share",
        "negative_wealth", "median_wealth", "children_support", "immigrants", "employment_rate")),
    "careful": (mark("Costs and risks"), (
        "home_value_house", "home_value_flat", "land_tax", "municipal_tax", "old_homes", "oil_gas_heating",
        "district_heating",
        "burglary", "sea_flood", "rain", "population_forecast", "broadband")),
}


LAYOUTS = {"cards": mark("Cards"), "table": mark("Table")}

# Measures whose headline figure averages several years or covers a different period than a year.
AVERAGED = {"crime", "burglary", "new_homes", "unemployment", "road_injuries"}


def digits(value: float, decimals: int) -> int:
    """A whole number is written whole: 30, never 30.0 or 30.00. A figure that only rounds to a whole number keeps
    its decimals, so 2.958 is 3.0 beside 3.8, not 3 (audit of 22 December 2026)."""
    return 0 if float(value) == round(float(value)) else decimals


def text(value, decimals: int) -> str:
    """A figure as written on the page; a missing one is a dash, never 0."""
    if value is None or pd.isna(value):
        return "—"
    return i18n.number(value, digits(value, decimals))


MEDIAN = "median"  # the typical municipality: the middle figure of the municipalities


def name_of(data, code: str) -> str:
    """An area's name on the page; the typical municipality has no entry among the areas."""
    return t("Typical municipality") if code == MEDIAN else data.names[code]


def value(data, code: str, key: str):
    if code == MEDIAN:
        middle = data.facts.reindex(data.towns)[key].median() if key in data.facts.columns else None
        return None if middle is None or pd.isna(middle) else float(middle)
    if code not in data.facts.index or key not in data.facts.columns:
        return None
    found = data.facts.at[code, key]
    return None if pd.isna(found) else float(found)


def compared_lines(data, pick, *, national: bool = True, typical: bool = True) -> list[tuple[str, str, str, str]]:
    """What a chart draws: (code, name, colour, line style) for the chosen area, each area compared
    with it, then the country and the typical municipality when the reader asked for them."""
    colour = theme.colours()
    lines = [(pick.area, name_of(data, pick.area), colour["area"], "solid")]
    for place, code in enumerate(pick.codes[1:]):
        shade, dash, _ = theme.compared(place)
        lines.append((code, name_of(data, code), shade, dash))
    if national and pick.national and "000" not in pick.codes:
        lines.append(("000", name_of(data, "000"), colour["grey"], "dot"))
    if typical and pick.typical:
        lines.append((MEDIAN, name_of(data, MEDIAN), colour["grey"], "dashdot"))
    return lines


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
    if not unit or figure == "—":  # a missing figure is a dash alone: "— km" reads as a measured distance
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


def tile(data, i, pick, history: dict | None = None) -> str:
    colour = theme.colours()
    area = pick.area
    mine = value(data, area, i.key)
    country = value(data, "000", i.key)
    typical = value(data, MEDIAN, i.key)
    everyone = data.facts.reindex(data.towns)[i.key].dropna().tolist() if i.key in data.facts else []
    notes, marks = [], [(mine, colour["area"])] if mine is not None else []
    for place, code in enumerate(c for c in pick.codes[1:]):
        shade, _, _ = theme.compared(place)
        theirs = value(data, code, i.key)
        notes.append(f'<b style="color:{shade}">●</b> {html.escape(data.names[code])}: {text(theirs, i.decimals)}')
        if theirs is not None:
            marks.append((theirs, shade))
    if country is not None and i.key != "population" and area != "000" and pick.national:
        notes.append(t("Denmark: {value}", value=text(country, i.decimals)))
    if typical is not None and i.key != "population" and pick.typical:
        notes.append(t("Typical municipality: {value}", value=text(typical, i.decimals)))
    drawing = ""
    # The country's total would sit far off any scale of single municipalities.
    if everyone and i.key != "population":
        drawing = theme.strip(
            everyone, marks, country if pick.national else None,
            t("lowest {value}", value=text(min(everyone), i.decimals)),
            t("highest {value}", value=text(max(everyone), i.decimals)),
            median=typical if pick.typical else None,
        )
    drawing += trend(i, (history or {}).get((i.key, area)),
                     (history or {}).get((i.key, "000")) if area != "000" else None, colour["area"])
    standing = ""
    if mine is not None and everyone and data.levels[area] == "municipality":
        standing = standing_among(mine, everyone) + ". "
    # A % sign follows the figure directly in English, after a space that does not break in Danish.
    gap = "\u00a0" if i.unit.startswith("%") and i18n.percent_gap() else ""
    # A missing figure is a dash alone, with a word on why: "—km" read as a measured distance.
    tight = " tight" if i.unit.startswith("%") else ""
    unit = f'<span class="unit{tight}">{gap}{html.escape(t(i.unit))}</span>' if mine is not None else ""
    if mine is None:
        notes.insert(0, html.escape(t("A dash means no figure is published.")))
    return (
        f'<div class="tile" style="--accent:{theme.ACCENTS[i.domain]}">'
        f'<div class="name">{html.escape(label(i))}</div>'
        f'<div class="value">{text(mine, i.decimals)}{unit}</div>'
        f'<div class="note">{"<br>".join(notes)}</div>'
        f"{drawing}"
        f'<div class="note">{standing}{html.escape(t(i.help))} ({i18n.period(data.periods.get(i.key, ""))})</div>'
        "</div>"
    )


def number_of(figure: float | None, decimals: int) -> float | None:
    """A figure as a number rounded to its decimals, or nothing when it is missing."""
    return None if figure is None or pd.isna(figure) else round(float(figure), decimals)


def place_of(mine: float | None, everyone: pd.Series) -> tuple[int | None, float | None]:
    """The rank among the municipalities (1 = highest) and the share of them that are lower."""
    if mine is None or len(everyone) < 20:
        return None, None
    return int((everyone > mine).sum()) + 1, round(float((everyone < mine).mean()) * 100)


def scorecard(data, pick, shown: list, ordered_domains: list[str]) -> None:
    """Every measure of the audience as one table: the area, those compared, the country and the typical
    municipality side by side, and where the area stands. Headings stay while it scrolls; a click sorts."""
    names = [data.names[c] for c in pick.codes]
    rows = []
    for domain in ordered_domains:
        for i in (m for m in shown if m.domain == domain):
            everyone = data.facts.reindex(data.towns)[i.key].dropna() if i.key in data.facts else pd.Series(dtype=float)
            mine = value(data, pick.area, i.key)
            rank, higher = (place_of(mine, everyone) if data.levels[pick.area] == "municipality"
                            and i.key not in ("population", "pm25") else (None, None))
            unit = t(i.unit)
            row = {t("Measure"): f"{label(i)}, {unit}" if unit else label(i),
                   t("Section"): t(context.DOMAINS[domain])}
            # Figures stay numbers, so that a click sorts them as numbers; a missing one is left blank.
            for code, name in zip(pick.codes, names):
                row[name] = number_of(value(data, code, i.key), i.decimals)
            if pick.national and "000" not in pick.codes:
                row[t("Denmark")] = number_of(value(data, "000", i.key), i.decimals)
            if pick.typical:
                row[t("Typical municipality")] = number_of(value(data, MEDIAN, i.key), i.decimals)
            # One heading serves every measure, and some are published for fewer municipalities (84 for day care),
            # so the heading names no count; the caption says the rank is among those with a figure.
            row[t("Rank")] = rank
            row[t("Higher than, %")] = higher
            rows.append(row)
    frame = pd.DataFrame(rows)
    rank_column, share_column = frame.columns[-2], frame.columns[-1]
    st.caption(theme.hint(
        mark("Click a heading to sort, for example by where {name} stands. Rank: 1 = highest, among the municipalities with a figure. Higher than: the share of "
        "municipalities that are lower, shown as a bar."),
        mark("Higher than: the share of municipalities that are lower, shown as a bar."), name=data.names[pick.area]))
    formats = {c: "localized" for c in frame.columns[2:-2]}
    theme.table(frame, {**formats, rank_column: "%d", share_column: "%d"}, bars={share_column: (0, 100)},
                height=min(38 + 35 * len(frame), 38 + 35 * 14))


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
    layout = i18n.choose(
        st.segmented_control, t("Show as"), list(LAYOUTS), names=LAYOUTS.get,
        default=None if "layout" in st.session_state else "cards", key="layout",
        persist_state="session", required=True,
    ) or "cards"
    if layout == "cards":
        legend = f'<span style="--dot:{colour["area"]}">{html.escape(name)}</span>'
        for place, code in enumerate(pick.codes[1:]):
            legend += f'<span style="--dot:{theme.compared(place)[0]}">{html.escape(data.names[code])}</span>'
        if pick.area != "000" and pick.national:
            legend += f'<span class="bar">{t("All Denmark")}</span>'
        if pick.typical:
            legend += f'<span class="mid">{t("Typical municipality")}</span>'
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
    flat = [d for side in see.SIDES for d in ordered
            if see.side_of(d) == side and any(i.domain == d for i in shown)]
    if layout == "table":
        scorecard(data, pick, shown, flat)
    for side in see.SIDES:
        domains = [d for d in ordered if see.side_of(d) == side and any(i.domain == d for i in shown)]
        if not domains or layout == "table":
            continue
        theme.side(side)
        for domain in domains:
            theme.section(t(context.DOMAINS[domain]), domain)
            tiles = "".join(tile(data, i, pick, years)
                            for i in shown if i.domain == domain)
            st.markdown(f'<div class="tiles">{tiles}</div>', unsafe_allow_html=True)
    st.caption(t(
        "A higher figure is not always better, so read what each measure counts. Figures: Statistics Denmark; "
        "weather from DMI; solar and wind from Energinet ([www.energidataservice.dk](https://www.energidataservice.dk)), per "
        "resident by our calculation; nature, bathing, air and flood figures from Danmarks "
        "Miljøportal, Aarhus University and the state's draft flood maps."
    ))
