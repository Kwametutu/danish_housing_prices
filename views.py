"""The four views. Each takes the shared selection and draws; none fetches anything."""

import datetime as dt
from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import housing
import market

BLUE, ORANGE, GREY = "#2a78d6", "#e0662a", "#898781"
VIEWS = {"price": "Price", "ranking": "Ranking", "official": "Official index", "about": "About"}
PERIODS = {"5y": "5 years", "2004": "Since 2004", "1992": "Since 1992"}
GROUPS = {"gc": "Greater Copenhagen", "zealand": "Sjælland", "all": "All 46"}
FEW_SALES = 20  # below this a price can swing a lot from one quarter to the next
# key -> (label, column, True when the highest comes first, how the order reads)
SORTS = {
    "price": ("Price per m²", "price_per_m2", True, "highest price first"),
    "change": ("1-year change", "change_1y", True, "biggest rise first"),
    "sold": ("Homes sold", "sales", True, "most sales first"),
    "days": ("Days on market", "days_on_market", False, "quickest to sell first"),
}
MEASURES = {
    "index": ("Price index", "price_index", ".1f", "Price index, 2022 = 100"),
    "average": ("Average price", "avg_price_dkk_million", ".2f", "Average price per sale, DKK million"),
}
# A quarter is normally out within three months of its end; past this the page says so.
OVERDUE_DAYS = 200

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


@dataclass
class Data:
    m2: pd.DataFrame
    index: pd.DataFrame
    areas: pd.DataFrame
    codes: list
    names: dict
    groups: dict
    levels: dict
    provinces: dict
    latest: dict
    released: str
    updated: str
    revised: int


@dataclass
class Selection:
    area: str
    kind: str
    other: str | None


def data_version() -> str:
    """Changes whenever the published files do, so a cached copy is never outlived."""
    return "|".join(f"{p.name}:{p.stat().st_mtime_ns}" for p in sorted(housing.GOLD.iterdir()))


@st.cache_data(show_spinner=False)
def load(version: str) -> Data:
    m2, towns, released = market.load()
    index, areas, sources = housing.load()
    for fact in (m2, index):
        fact["date"] = pd.to_datetime({"year": fact.year, "month": fact.quarter * 3 - 2, "day": 1})
    index["avg_price_dkk_million"] = index.avg_price_dkk_thousand / 1000
    municipalities = towns[towns.level == "municipality"].sort_values("area_name")
    wider = towns[towns.level != "municipality"]
    revisions = housing.GOLD / "revisions.csv"
    return Data(
        m2=m2,
        index=index,
        areas=areas,
        codes=[*municipalities.area_code, *wider.area_code],
        names=dict(zip(towns.area_code, towns.area_name)),
        groups=dict(zip(towns.area_code, towns.area_group)),
        levels=dict(zip(towns.area_code, towns.level)),
        provinces=dict(zip(towns.area_code, towns.province_code.fillna(""))),
        latest={k: market.latest(m2, k).set_index("area_code") for k in housing.PROPERTY_TYPES},
        released=released,
        updated=sources["table_updated"]["EJ56"],
        revised=len(pd.read_csv(revisions)) if revisions.exists() else 0,
    )


def group_of(data: Data, code: str) -> str:
    """The ranking a selected area belongs in."""
    return {"Greater Copenhagen": "gc", "Sjælland": "zealand"}.get(data.groups[code], "all")


def option(data: Data, code: str) -> str:
    """An area as listed in a drop-down.

    This text is also what a link to the page holds, so it must not depend on any other
    choice: a label that changed with the property type sent readers back to Copenhagen.
    """
    name = data.names[code]
    if data.levels[code] == "municipality":
        name = f"{name} · {data.groups[code]}"
    return name


def wider_with_price(data: Data, code: str, kind: str) -> str | None:
    """The smallest area around ``code`` that does have a latest price."""
    province = data.provinces[code]
    region = {"01": "084", "02": "084", "03": "084", "04": "084", "05": "085", "06": "085"}.get(province)
    for wider in (province, region, "000"):
        if wider and wider != code and pd.notna(data.latest[kind].price_per_m2.get(wider)):
            return wider
    return None


def quarter_of(row) -> str:
    return f"{int(row.year)} Q{int(row.quarter)}" + (" (preliminary)" if row.preliminary else "")


def _value(frame: pd.DataFrame, code: str, column: str):
    if code not in frame.index:
        return None
    value = frame.at[code, column]
    return None if pd.isna(value) else float(value)


def _years_back(data: Data, code: str, kind: str, years: int, column: str):
    """A figure the same quarter ``years`` earlier than the latest, or None."""
    now = data.latest[kind].iloc[0]
    row = data.m2[
        (data.m2.area_code == code) & (data.m2.property_code == kind)
        & (data.m2.year == now.year - years) & (data.m2.quarter == now.quarter)
    ][column]
    return None if row.empty or pd.isna(row.iloc[0]) else float(row.iloc[0])


def _percent(now, before):
    return None if now is None or not before else (now / before - 1) * 100


def _fmt(value, pattern: str) -> str:
    return housing.fmt(value, pattern)


def _yearly(change, pattern: str):
    """A change in a year in words, or None when there is nothing to compare with."""
    if change is None:
        return None
    if round(change) == 0:
        return "no change in a year"
    text = pattern.format(change)
    if abs(round(change)) == 1:
        text = text.replace(" days", " day")
    return f"{text} in a year"


def _period(frame: pd.DataFrame, key: str) -> pd.DataFrame:
    if key == "5y":
        order = frame.year * 4 + frame.quarter
        return frame[order > order.max() - 21]
    return frame[frame.year >= int(key)]


def chart(frame, column, lines, value_format, height) -> None:
    """Quarterly lines, one per (area code, name, colour, dash); gaps stay gaps."""
    figure = go.Figure()
    for code, name, colour, dash in lines:
        series = frame[frame.area_code == code]
        if series[column].notna().any():
            figure.add_scatter(
                x=series.date, y=series[column], name=name, mode="lines+markers",
                marker={"color": colour, "size": (housing.alone(series[column]) * 5).tolist()},
                line={"color": colour, "width": 2.2, "dash": dash},
                hovertemplate="%{y:" + value_format + "}",
            )
    if not figure.data:
        st.caption("Nothing to draw for this choice.")
        return
    preliminary = frame[frame.preliminary].date
    if len(preliminary):
        figure.add_vrect(x0=preliminary.min(), x1=preliminary.max(), fillcolor=GREY,
                         opacity=0.15, line_width=0)
    figure.update_layout(
        height=height,
        margin={"l": 0, "r": 0, "t": 8, "b": 0},
        hovermode="x unified",
        showlegend=len(figure.data) > 1,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
        xaxis={"fixedrange": True, "hoverformat": "%Y Q%q"},
        yaxis={"fixedrange": True, "rangemode": "tozero"},
    )
    st.plotly_chart(figure, config={"displayModeBar": False})


def _lines(data: Data, area: str, other: str | None, with_denmark: bool = True) -> list:
    lines = [(area, data.names[area], BLUE, "solid")]
    if other and other != area:
        lines.append((other, data.names[other], ORANGE, "solid"))
    if with_denmark and "000" not in (area, other):
        lines.append(("000", data.names["000"], GREY, "dot"))
    return lines


def _period_control() -> str:
    return st.radio(
        "Period", list(PERIODS), format_func=PERIODS.get, index=1, horizontal=True,
        key="from", bind="query-params", persist_state="session", label_visibility="collapsed",
    )


def _show(code: str) -> None:
    st.session_state["area"] = code


# --- Price -------------------------------------------------------------------------------


def price(data: Data, pick: Selection) -> None:
    latest = data.latest[pick.kind]
    when = latest.iloc[0]
    kind = housing.PROPERTY_TYPES[pick.kind]
    name = data.names[pick.area]
    now = _value(latest, pick.area, "price_per_m2")
    st.markdown(f"#### {kind} in {name}, {quarter_of(when)}")

    if now is None:
        count = _value(latest, pick.area, "sales")
        few = count is not None and count < 5
        st.warning(
            f"No price per square metre is published for {kind.lower()} in {name} this quarter"
            + (", because there were fewer than five sales." if few else ".")
        )
        wider = wider_with_price(data, pick.area, pick.kind)
        if wider:
            st.button(f"Show {data.names[wider]} instead", on_click=_show, args=(wider,))

    change = _value(latest, pick.area, "change_1y")
    national = _value(latest, "000", "price_per_m2")
    against = _percent(now, national)
    five = _percent(now, _years_back(data, pick.area, pick.kind, 5, "price_per_m2"))
    sold = _value(latest, pick.area, "sales")
    sold_change = _percent(sold, _years_back(data, pick.area, pick.kind, 1, "sales"))
    days = _value(latest, pick.area, "days_on_market")
    days_before = _years_back(data, pick.area, pick.kind, 1, "days_on_market")
    with st.container(horizontal=True, key="cards"):
        # A rising price is good news to an owner and bad to a buyer, so it has no colour.
        st.metric("Price per m², DKK", _fmt(now, "{:,.0f}"), border=True, delta_color="off",
                  delta=None if change is None else f"{change:+.1f}% in a year")
        st.metric("Homes sold", _fmt(sold, "{:,.0f}"), border=True, delta_color="off",
                  delta=_yearly(sold_change, "{:+.0f}%"))
        st.metric("Days on market", _fmt(days, "{:,.0f}"), border=True, delta_color="off",
                  delta=None if days is None or days_before is None
                  else _yearly(days - days_before, "{:+.0f} days"))
        if pick.area == "000":
            st.metric("Price over 5 years", _fmt(five, "{:+.0f}%"), border=True)
        else:
            st.metric("All Denmark, DKK per m²", _fmt(national, "{:,.0f}"), border=True,
                      delta_color="off", delta_arrow="off",
                      delta=None if against is None else f"here {against:+.0f}%")

    if now is not None and change is not None:
        words = f"{kind} in {name} sold for DKK {now:,.0f} per m², " + (
            "the same as a year earlier" if round(change, 1) == 0
            else f"{abs(change):.1f}% {'more' if change > 0 else 'less'} than a year earlier"
        )
        if pick.area != "000" and against is not None:
            words += (
                f" and {now / national:.1f} times the Danish average" if against >= 100
                else f" and {abs(against):.0f}% {'above' if against > 0 else 'below'} the Danish average"
            )
        if five is not None:
            words += f". Over five years the price has {'risen' if five > 0 else 'fallen'} {abs(five):.0f}%"
        st.markdown(words + ".")

    if pick.other:
        side_by_side(data, pick)

    st.markdown("**Sale price per square metre, DKK**")
    period = _period_control()
    chosen = _period(data.m2[data.m2.property_code == pick.kind], period)
    lines = _lines(data, pick.area, pick.other)
    for code, label, *_ in lines:
        if chosen[chosen.area_code == code].price_per_m2.isna().all():
            st.caption(f"No price is published for {label} in this period.")
    chart(chosen, "price_per_m2", lines, ",.0f", 360)
    st.caption(
        "Shaded: the latest four quarters, which are preliminary. A gap is a quarter with "
        "no published figure." + (" Figures before 2004 use another method." if period == "1992" else "")
    )

    st.markdown("**Homes sold per quarter**")
    chart(chosen[chosen.year >= 2004], "sales",
          _lines(data, pick.area, pick.other, with_denmark=False), ",.0f", 220)
    if period == "1992":
        st.caption("Sales are published from 2004.")


def side_by_side(data: Data, pick: Selection) -> None:
    latest = data.latest[pick.kind]
    codes = [pick.area, pick.other] + ([] if "000" in (pick.area, pick.other) else ["000"])
    five = lambda c: _percent(
        _value(latest, c, "price_per_m2"), _years_back(data, c, pick.kind, 5, "price_per_m2")
    )
    rows = [
        ("Price per m², DKK", lambda c: _fmt(_value(latest, c, "price_per_m2"), "{:,.0f}")),
        ("Change in 1 year", lambda c: _fmt(_value(latest, c, "change_1y"), "{:+.1f}%")),
        ("Change in 5 years", lambda c: _fmt(five(c), "{:+.0f}%")),
        ("Homes sold", lambda c: _fmt(_value(latest, c, "sales"), "{:,.0f}")),
        ("Days on market", lambda c: _fmt(_value(latest, c, "days_on_market"), "{:,.0f}")),
    ]
    table = ["| | " + " | ".join(data.names[c] for c in codes) + " |",
             "|:---|" + "---:|" * len(codes)]
    table += ["| " + " | ".join([label, *(cell(c) for c in codes)]) + " |" for label, cell in rows]
    st.markdown("\n".join(table))


# --- Ranking -----------------------------------------------------------------------------


def ranking(data: Data, pick: Selection) -> None:
    latest = data.latest[pick.kind]
    kind = housing.PROPERTY_TYPES[pick.kind]
    # The ranking follows the area picked, until the reader chooses another group.
    if st.session_state.get("_group_follows") != pick.area:
        if "_group_follows" in st.session_state or "group" not in st.query_params:
            st.session_state["group"] = group_of(data, pick.area)
        st.session_state["_group_follows"] = pick.area
    elif "group" not in st.session_state:
        st.session_state["group"] = group_of(data, pick.area)

    st.markdown(f"#### {kind} by municipality, {quarter_of(latest.iloc[0])}")
    left, right = st.columns([3, 2], vertical_alignment="bottom")
    group = left.radio("Rank within", list(GROUPS), format_func=GROUPS.get, horizontal=True,
                       key="group", bind="query-params", persist_state="session")
    sort = right.selectbox("Sort by", list(SORTS), format_func=lambda k: SORTS[k][0],
                           key="sort", bind="query-params", persist_state="session")
    _, column, highest_first, order_words = SORTS[sort]

    towns = [c for c in data.codes if data.levels[c] == "municipality"]
    inside = [c for c in towns if group == "all" or group_of(data, c) == group]
    ranked = latest.reindex(inside).sort_values(column, ascending=not highest_first, na_position="last")
    marked = [c for c in (pick.area, pick.other) if c]
    outside = [c for c in marked if c in towns and c not in inside]

    def line(place, code):
        row = latest.reindex([code]).iloc[0]
        few = pd.notna(row.price_per_m2) and pd.notna(row.sales) and row.sales < FEW_SALES
        cells = [
            place,
            data.names[code],
            _fmt(row.price_per_m2, "{:,.0f}"),
            _fmt(row.change_1y, "{:+.1f}%"),
            _fmt(row.sales, "{:,.0f}") + (" ⚠" if few else ""),
            _fmt(row.days_on_market, "{:,.0f}"),
        ]
        if code in marked:
            cells = [f"**{c}**" if c else c for c in cells]
            cells[1] = ("🔵 " if code == pick.area else "🟠 ") + cells[1]
        return "| " + " | ".join(cells) + " |"

    rows = ["| # | Municipality | DKK/m² | 1 year | Sold | Days |",
            "|---:|:---|---:|---:|---:|---:|"]
    place = 0
    for code, value in ranked[column].items():
        place += pd.notna(value)
        rows.append(line(str(place) if pd.notna(value) else "", code))
    rows += [line("", code) for code in outside]
    without = int(ranked.price_per_m2.isna().sum())
    note = f"{len(ranked)} municipalities, {order_words}."
    if without:
        note += f" {without} had too few sales for a price (—)."
    shaky = ranked[ranked.price_per_m2.notna() & (ranked.sales < FEW_SALES)]
    if len(shaky):
        note += f" ⚠ fewer than {FEW_SALES} sales: read that price and its change with care."
    if outside:
        note += f" {', '.join(data.names[c] for c in outside)}: outside this group, shown at the end."
    if data.levels[pick.area] != "municipality":
        note += " Pick a municipality above to see it marked."
    st.caption(note)
    st.markdown("\n".join(rows))
    st.caption(
        "Greater Copenhagen: the municipalities of City of Copenhagen, Copenhagen environs and "
        "North Zealand. Sjælland: those of Region Zealand, including Lolland, Falster and Møn. "
        "Bornholm is only under All 46."
    )


# --- Official index ----------------------------------------------------------------------


def official(data: Data, pick: Selection) -> None:
    kind = housing.PROPERTY_TYPES[pick.kind]
    # Statistics Denmark stops at the province, so a municipality is shown as its province.
    wider = lambda code: data.provinces[code] if data.levels[code] == "municipality" else code
    area = wider(pick.area)
    other = wider(pick.other) if pick.other else None
    names = dict(zip(data.areas.area_code, data.areas.area_name))
    fact = data.index[data.index.property_code == pick.kind]
    order = fact.year * 4 + fact.quarter
    latest = fact[order == order.max()].set_index("area_code")
    when = latest.iloc[0]

    st.markdown(f"#### {kind} in {names[area]}, {quarter_of(when)}")
    if area != pick.area:
        st.caption(
            f"Statistics Denmark publishes no figures for single municipalities, so this is "
            f"{names[area]}, which includes {data.names[pick.area]}."
        )
    if pick.other and other == area:
        st.caption(
            f"{data.names[pick.other]} is in the same area, so there is nothing to compare here. "
            "The Price view compares the two."
        )
    elif other and other != pick.other:
        st.caption(
            f"For the comparison, {data.names[pick.other]} is shown as {names[other]}."
        )
    before = fact[order == order.max() - 4].set_index("area_code")
    average = _value(latest, area, "avg_price_dkk_million")
    average_change = _percent(average, _value(before, area, "avg_price_dkk_million"))
    yearly = _value(latest, area, "yoy_change_pct")
    if _value(latest, area, "price_index") is None and average is None:
        st.warning(f"Statistics Denmark publishes no figures for {kind.lower()} in {names[area]}.")
    with st.container(horizontal=True):
        st.metric("Price index (2022 = 100)", _fmt(_value(latest, area, "price_index"), "{:.1f}"),
                  border=True, delta=None if yearly is None else f"{yearly:+.1f}% in a year")
        st.metric("Average price, DKK million", _fmt(average, "{:.2f}"), border=True,
                  delta=None if average_change is None else f"{average_change:+.1f}% in a year")
        st.metric("Sales behind the average", _fmt(_value(latest, area, "sales_in_price"), "{:,.0f}"),
                  border=True)

    measure = st.radio(
        "Chart shows", list(MEASURES), format_func=lambda k: MEASURES[k][0], horizontal=True,
        key="measure", bind="query-params", persist_state="session",
    )
    _, column, value_format, title = MEASURES[measure]
    st.markdown(f"**{title}**")
    period = _period_control()
    lines = [(area, names[area], BLUE, "solid")]
    if other and other != area:
        lines.append((other, names[other], ORANGE, "solid"))
    if "000" not in (area, other):
        lines.append(("000", names["000"], GREY, "dot"))
    chart(_period(fact, period), column, lines, value_format, 360)
    st.caption(
        "Shaded: the latest four quarters, which are preliminary. Use the index to follow how "
        "prices have moved; the average also moves with which homes happened to be sold."
    )

    rows = ["| Area | Index | 1 year | DKK m | Sales |", "|:---|---:|---:|---:|---:|"]
    for code in names:
        row = latest.reindex([code]).iloc[0]
        cells = [
            names[code],
            _fmt(row.price_index, "{:.1f}"),
            _fmt(row.yoy_change_pct, "{:+.1f}%"),
            _fmt(row.avg_price_dkk_million, "{:.2f}"),
            _fmt(row.sales_in_price, "{:,.0f}"),
        ]
        if code in (area, other):
            cells = [f"**{c}**" for c in cells]
            cells[0] = ("🔵 " if code == area else "🟠 ") + cells[0]
        rows.append("| " + " | ".join(cells) + " |")
    st.markdown("**All areas, latest quarter**")
    st.markdown("\n".join(rows))


# --- About -------------------------------------------------------------------------------


def _day(text: str) -> str:
    day = dt.date.fromisoformat(text[:10])
    return f"{day.day} {day:%B %Y}"


def about(data: Data, pick: Selection) -> None:
    st.markdown("#### Reading the figures")
    st.markdown(
        "- Prices are from completed sales, not asking prices.\n"
        "- No price per square metre is published where a municipality had too few sales in "
        "a quarter. A figure resting on few sales can jump.\n"
        "- A price per square metre also moves with which homes were sold.\n"
        "- The latest four quarters are preliminary and can change. Statistics Denmark says "
        "preliminary average prices are underestimated, and finds no significant bias in the "
        "preliminary index.\n"
        "- These are averages of many sales and say nothing about one home. The public "
        "valuation of an address is on "
        "[Vurderingsportalen](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/); "
        "it is not a sale price."
    )
    st.markdown("#### The kinds of home")
    st.markdown(
        "| Here | Finans Danmark | Statistics Denmark |\n|:---|:---|:---|\n"
        "| Houses | Detached and terraced houses | One-family houses |\n"
        "| Flats | Owner-occupied flats | Owner-occupied flats |\n"
        "| Holiday homes | Holiday homes | Weekend cottages |"
    )
    st.markdown("#### The areas")
    st.markdown(
        "**Greater Copenhagen** here means City of Copenhagen, Copenhagen environs and North "
        "Zealand, without Bornholm. **Sjælland** means Region Zealand, including Lolland, "
        "Falster and Møn, but not Copenhagen or North Zealand. **Capital Region** is Greater "
        "Copenhagen plus Bornholm and Christiansø."
    )
    with st.expander("Municipalities in each area"):
        for row in data.areas[data.areas.area_code != "000"].itertuples():
            st.markdown(f"**{row.area_name}:** {row.municipalities}")
    st.markdown("#### Updates")
    st.markdown(
        "The publishers are checked every day and the page is updated when they release a new "
        "quarter." + (f" The last update revised {data.revised:,} earlier figures." if data.revised else "")
    )
    st.markdown("#### Sources and terms")
    st.markdown(
        "**Finans Danmark**, Boligmarkedsstatistikken, tables BM010, BM020 and BM030 "
        "([StatBank](https://rkr.statbank.dk/statbank5a); [method, in Danish]"
        "(https://finansdanmark.dk/tal-og-data/boligstatistik/definitioner-og-metode/"
        f"metodenotat-boligmarkedsstatistikken/)), released {_day(data.released)}. Its terms "
        f"for its website: “{FD_LICENCE}” ([source](https://finansdanmark.dk/en/disclaimer/))."
    )
    st.markdown(
        "**Statistics Denmark**, [StatBank.dk/ej56](https://www.statbank.dk/ej56) and "
        f"[StatBank.dk/ejen77](https://www.statbank.dk/ejen77), updated {_day(data.updated)}. "
        f"Its licence: “{DST_LICENCE}” ([source](https://www.dst.dk/en/presse/kildeangivelse))."
    )
    st.markdown("Selection, ranking, the comparisons and the changes over time are our own.")


def overdue(data: Data, today: dt.date) -> bool:
    """True when either publisher's newer quarter should have been out long ago."""
    for fact in (data.m2, data.index):
        quarter = int((fact.year * 4 + fact.quarter - 1).max())
        year, month = quarter // 4, quarter % 4 * 3 + 3
        end = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
        if (today - end).days > OVERDUE_DAYS:
            return True
    return False


def footer(data: Data) -> None:
    st.divider()
    if overdue(data, dt.date.today()):
        st.info("A newer quarter should be out by now, so these figures may be behind.")
    st.caption(
        f"Source: Finans Danmark (released {_day(data.released)}) and Statistics Denmark "
        f"(updated {_day(data.updated)}). Method and terms are under About."
    )


DRAW = {"price": price, "ranking": ranking, "official": official, "about": about}
