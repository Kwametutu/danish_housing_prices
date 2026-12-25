"""The data every view reads, and the price view. Nothing here fetches anything."""

import dataclasses
import datetime as dt
import json
from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import by_postcode
import context
import device
import distances
import emissions
import history
import housing
import i18n
import market
import parishes
import places
import postcodes
import theme
import waste
from i18n import mark, t

LAND_TAX_REFORM = 2024  # a new basis for land tax: rates before and after cannot be compared (taxes.REFORM)

# Page -> its name. Listed section by section: the menu hides pages by their position.
VIEWS = {
    "price": mark("Home prices"),
    "economy": mark("Rates and economy"),
    "find": mark("Find an area"),
    "profile": mark("Area profile"),
    "homes": mark("Home types"),
    "nature": mark("Climate and nature"),
    "transport": mark("Getting around"),
    "sdg": mark("Sustainable Development Goals"),
    "circular": mark("Waste and recycling (experimental)"),
    "afford": mark("Affordability"),
    "tax": mark("Taxes"),
    "buy": mark("Before you buy"),
    "sources": mark("Sources"),
}
# The question each page answers, written under the menu; the readme's page table repeats them.
QUESTIONS = {
    "price": mark("What do homes sell for, which postcodes cost more, and how many are sold?"),
    "economy": mark("What are interest rates and inflation now, and have prices increased in real terms?"),
    "find": mark("Which municipalities fit my budget, commute, safety, nature and flood limits?"),
    "profile": mark("What is a municipality like, how has it changed, and how far is day care and school?"),
    "homes": mark("What kinds of home are there, how has the mix changed since 2010, and how many are holiday homes?"),
    "nature": mark("Could it flood, what has the weather been since 1992, and what climate lies ahead?"),
    "sdg": mark("How does a municipality score on the UN Sustainable Development Goals that can be measured, and what is left out?"),
    "circular": mark("How much household waste does each kind of municipality produce, and how much is recycled?"),
    "transport": mark("Which trains, metro and light rail serve a municipality, and where can I change?"),
    "afford": mark("What would a home cost a month, and how much cash is needed on the day?"),
    "tax": mark("What are the tax rates, how have they changed, and what would I pay on this home?"),
    "buy": mark("What must I get from the seller, sort out and check before I sign?"),
    "sources": mark("Where does each figure come from, and how fresh is it?"),
}
# The menu's top row: section -> (name, icon, its pages), in the order a buyer asks: what
# homes cost, where to look, what you can carry, what to check before signing.
SECTIONS = {
    "prices": (mark("Prices"), "monitoring", ("price", "economy")),
    "areas": (mark("Areas"), "map", ("find", "profile", "homes", "nature", "transport")),
    "environment": (mark("Environment"), "eco", ("sdg", "circular")),
    "costs": (mark("Costs"), "calculate", ("afford", "tax")),
    "guide": (mark("Buying guide"), "checklist", ("buy", "sources")),
}
# Names pages have had before, so that a shared link still opens them.
EARLIER = {"Prices": "price", "Economy": "economy", "Nature & risk": "nature", "Rates & economy": "economy",
           "Climate & nature": "nature", "Can I afford it?": "afford"}


def section_of(view: str) -> str:
    return next(key for key, (_, _, pages) in SECTIONS.items() if view in pages)


def view_of(link: str) -> str | None:
    """The page a link names, by its present name or one it had before."""
    first, _, rest = link.partition(" ")
    # While the menu had emojis, a name started with one.
    words = link if any(letter.isalpha() for letter in first) else rest
    for key, name in VIEWS.items():
        if words == name or words in {danish.get(name) for danish in i18n.TRANSLATIONS.values()}:
            return key
    return EARLIER.get(words)


PERIODS = {"5y": mark("Last 5 years"), "2004": mark("Since 2004"), "1992": mark("Since 1992")}
MEASURES = {
    "index": (mark("Price index"), "price_index", ".1f", mark("Price index (2022 = 100)")),
    "average": (mark("Average price"), "avg_price_dkk_million", ".2f", mark("Average price, DKK million")),
}
# A quarter is normally out within three months of its end; past this the page says so.
OVERDUE_DAYS = 200
# Bornholm lies far to the east; the map draws it nearer, in the open sea east of
# Jutland, so the rest stays large.
BORNHOLM, SHIFT = "400", (-2.45, 1.65)


@dataclass
class Data:
    m2: pd.DataFrame
    index: pd.DataFrame
    areas: pd.DataFrame
    codes: list
    names: dict
    groups: dict
    kinds: dict          # municipality -> Statistics Denmark's group, "1" capital to "5" rural
    levels: dict
    provinces: dict
    latest: dict
    released: str
    updated: str  # of the house-price table (EJ56)
    statbank: str  # the newest release of any StatBank table of Statistics Denmark
    newest: str  # the newest release of any publisher: what the header calls "Data updated"
    revised: int
    towns: list
    facts: pd.DataFrame
    periods: dict
    economy: pd.DataFrame
    geo: dict
    taxes: pd.DataFrame
    stock: pd.DataFrame
    releases: dict
    postcode_prices: pd.DataFrame
    postcode_areas: pd.DataFrame
    places: pd.DataFrame
    parishes: pd.DataFrame
    parish_facts: pd.DataFrame
    distances: pd.DataFrame
    emissions: pd.DataFrame
    emission_sources: dict
    history: pd.DataFrame
    weather: pd.DataFrame
    ahead: pd.DataFrame
    sdg_dim: pd.DataFrame
    sdg_scores: pd.DataFrame
    sdg_progress: pd.DataFrame
    waste: pd.DataFrame
    waste_gate: pd.DataFrame
    now: "Data | None" = None  # the newest figures, when these are of an earlier period


REFERENCES = {"national": mark("Denmark"), "median": mark("Typical municipality"),
              "both": mark("Both")}


@dataclass
class Selection:
    """What the reader has chosen: an area, a property type, up to three areas to compare with,
    and what stands for the rest of the country (Denmark as a whole, the typical municipality, or both)."""

    area: str
    kind: str
    others: tuple[str, ...] = ()
    reference: str = "national"
    period: str = "latest"  # "latest", a year ("2025") or a quarter ("2025 Q3")

    @property
    def other(self) -> str | None:
        """The first area compared, for the views that can show only one."""
        return self.others[0] if self.others else None

    @property
    def codes(self) -> tuple[str, ...]:
        """The chosen area and the areas compared with it, in the order they are drawn."""
        return (self.area, *[o for o in self.others if o != self.area])

    @property
    def national(self) -> bool:
        return self.reference in ("national", "both")

    @property
    def typical(self) -> bool:
        return self.reference in ("median", "both")


GEO = housing.DATA / "geo" / "municipalities.geojson"


def data_version() -> str:
    """Changes whenever the published files do, so a cached copy is never outlived."""
    files = [*sorted(housing.GOLD.iterdir()), GEO]
    return "|".join(f"{p.name}:{p.stat().st_mtime_ns}" for p in files)


def _moved(coordinates, east: float, north: float):
    if isinstance(coordinates[0], (int, float)):
        return [coordinates[0] + east, coordinates[1] + north]
    return [_moved(part, east, north) for part in coordinates]


def comparable(frame: pd.DataFrame) -> pd.DataFrame:
    """The yearly history without land-tax rates from before the 2024 reform, which cannot be compared with later ones."""
    old = (frame.indicator == "land_tax") & (frame.year < LAND_TAX_REFORM)
    return frame[~old].reset_index(drop=True)


def outlines() -> dict:
    """The municipalities' shapes, with Bornholm drawn nearer."""
    shapes = json.loads(GEO.read_text(encoding="utf-8"))
    for feature in shapes["features"]:
        if feature["id"] == BORNHOLM:
            geometry = feature["geometry"]
            geometry["coordinates"] = _moved(geometry["coordinates"], *SHIFT)
    return shapes


@st.cache_data(show_spinner=False)
def load(version: str) -> Data:
    m2, towns, released = market.load()
    index, areas, sources = housing.load()
    # A stamp with a time is a release; a date alone marks the period of the data (DMI, Energinet).
    releases = {name: stamp for name, stamp in sources["table_updated"].items() if "T" in stamp}
    for fact in (m2, index):
        fact["date"] = pd.to_datetime({"year": fact.year, "month": fact.quarter * 3 - 2, "day": 1})
    index["avg_price_dkk_million"] = index.avg_price_dkk_thousand / 1000
    municipalities = towns[towns.level == "municipality"].sort_values("area_name")
    wider = towns[towns.level != "municipality"]
    revisions = housing.GOLD / "revisions.csv"
    indicators = pd.read_csv(housing.GOLD / "fact_area_indicators.csv", dtype={"area_code": str, "period": str})
    return Data(
        towns=list(municipalities.area_code),
        facts=indicators.pivot(index="area_code", columns="indicator", values="value"),
        periods=indicators.groupby("indicator").period.max().to_dict(),
        economy=pd.read_csv(housing.GOLD / "fact_economy.csv", dtype={"month": str}),
        releases=json.loads((housing.GOLD / "sources.json").read_text(encoding="utf-8")),
        geo=outlines(),
        taxes=pd.read_csv(housing.GOLD / "fact_tax_rates.csv", dtype={"area_code": str}),
        stock=pd.read_csv(housing.GOLD / context.HOME_STOCK, dtype={"area_code": str}),
        history=comparable(pd.read_csv(housing.GOLD / history.FACT, dtype={"area_code": str})),
        distances=pd.read_csv(housing.GOLD / distances.FACT,
                              dtype={"postcode": str, "area_code": str}),
        emissions=pd.read_csv(housing.GOLD / emissions.FACT, dtype={"area_code": str, "top_sector": str}),
        emission_sources={source.name: json.loads(
            (housing.DATA / "reference" / f"{source.name}_source.json").read_text(encoding="utf-8"))
            for source in emissions.SOURCES},
        postcode_prices=pd.read_csv(
            housing.GOLD / postcodes.FACT, dtype={"postcode": str, "property_code": str}),
        postcode_areas=pd.read_csv(
            housing.GOLD / postcodes.DIM, dtype={"postcode": str, "area_code": str}),
        places=pd.read_csv(housing.GOLD / places.DIM, dtype={"postcode": str, "area_code": str}),
        parishes=pd.read_csv(housing.GOLD / parishes.DIM, dtype={"parish": str, "area_code": str}),
        parish_facts=pd.read_csv(housing.GOLD / parishes.FACT, dtype={"parish": str, "measure": "category"}),
        weather=pd.read_csv(housing.GOLD / "fact_weather_years.csv", dtype={"area_code": str}),
        ahead=pd.read_csv(housing.GOLD / "fact_climate_outlook.csv", dtype={"area_code": str}),
        sdg_dim=pd.read_csv(housing.GOLD / "dim_sdg_indicator.csv"),
        sdg_scores=pd.read_csv(housing.GOLD / "fact_sdg_scores.csv", dtype={"area_code": str, "key": str}),
        sdg_progress=pd.read_csv(housing.GOLD / "fact_sdg_progress.csv", dtype={"area_code": str, "key": str}),
        waste=pd.read_csv(housing.GOLD / waste.FACT, dtype={"area_code": str}),
        waste_gate=pd.read_csv(housing.GOLD / waste.GATE),
        m2=m2,
        index=index,
        areas=areas,
        codes=[*municipalities.area_code, *wider.area_code],
        names=i18n.Names(zip(towns.area_code, towns.area_name)),
        groups=dict(zip(towns.area_code, towns.area_group)),
        kinds=dict(zip(towns.area_code, towns.dst_group.fillna(""))),
        levels=dict(zip(towns.area_code, towns.level)),
        provinces=dict(zip(towns.area_code, towns.province_code.fillna(""))),
        latest={k: market.latest(m2, k).set_index("area_code") for k in housing.PROPERTY_TYPES},
        released=released,
        updated=sources["table_updated"]["EJ56"],
        statbank=max(v for k, v in releases.items() if not k.startswith("DNR")),  # DNR: the National Bank's
        newest=max([*releases.values(), released]),
        revised=len(pd.read_csv(revisions)) if revisions.exists() else 0,
    )


def bare_option(data: Data, code: str) -> str:
    """An area named as before 18 December 2026, without the municipality number."""
    name = data.names.english(code)
    if data.levels[code] == "municipality":
        # Bornholm is both a municipality and its own group.
        group = "municipality" if data.groups[code] == name else data.groups[code]
        name = f"{name} ({group})"
    return name


def option(data: Data, code: str) -> str:
    """An area as listed in a drop-down, with a municipality's number after its name so that the list
    can be searched by number (101 finds Copenhagen).

    This text is also what a link to the page holds, so it must not depend on any other
    choice: a label that changed with the property type sent readers back to Copenhagen.
    """
    label = bare_option(data, code)
    return f"{label} · {code}" if data.levels[code] == "municipality" else label


def shown_option(data: Data, code: str) -> str:
    """An area as the reader sees it in a drop-down: ``option`` in the reader's language."""
    if data.levels[code] != "municipality":
        return data.names[code]
    # Bornholm is both a municipality and its own group.
    group = (t("municipality") if data.groups[code] == data.names.english(code)
             else i18n.translated(data.groups[code]))
    return f"{data.names[code]} ({group}) · {code}"


PLACE = "place:"


def place_entries(data: Data) -> dict[str, tuple[str, str, str, str]]:
    """Every postcode, parish and town as a drop-down entry: ``place:12`` -> (place, kind, postcode, municipality).

    Many places lie in one municipality; choosing one opens the municipality it lies in.
    """
    return {f"{PLACE}{i}": (row.place, row.kind, "" if pd.isna(row.postcode) else str(row.postcode), row.area_code)
            for i, row in enumerate(data.places.itertuples())}


KINDS = {"postcode": mark("postcode"), "parish": mark("parish"), "town": mark("town"),
         "parish and town": mark("parish and town")}


def place_label(data: Data, entry: tuple[str, str, str, str], shown: bool) -> str:
    """A place as listed: ``2700 Brønshøj (postcode) → Copenhagen``, in the reader's language when ``shown``."""
    place, kind, postcode, code = entry
    kind = t(KINDS[kind]) if shown else kind
    municipality = data.names[code] if shown else data.names.english(code)
    return f"{postcode + ' ' if postcode else ''}{place} ({kind}) → {municipality}"


def earlier_option(data: Data, code: str) -> str:
    """How a link shared before 11 December 2026 named the area, with a dot before the group."""
    name = data.names.english(code)
    return f"{name} · {data.groups[code]}" if data.levels[code] == "municipality" else name


def wider_with_price(data: Data, code: str, kind: str) -> str | None:
    """The smallest area around ``code`` that does have a latest price."""
    province = data.provinces[code]
    region = housing.PROVINCES.get(province, (None, None))[1]
    for wider in (province, region, "000"):
        if wider and wider != code and pd.notna(market.latest_of(data.latest, kind).price_per_m2.get(wider)):
            return wider
    return None


def quarter_of(row) -> str:
    """When a row's figures are from: its quarter, or its year where it stands for a whole one."""
    when = i18n.quarter(int(row.year), int(row.quarter)) if int(row.quarter) else str(int(row.year))
    return t("{quarter} (preliminary)", quarter=when) if row.preliminary else when


def _value(frame: pd.DataFrame, code: str, column: str):
    if code not in frame.index:
        return None
    value = frame.at[code, column]
    return None if pd.isna(value) else float(value)


def _years_back(data: Data, code: str, kind: str, years: int, column: str, now=None):
    """A figure the same quarter ``years`` earlier than ``now`` (default: the latest), or None."""
    now = data.latest[kind].iloc[0] if now is None else now
    if not int(now.quarter):  # a whole year against a whole year
        return _value(market.yearly(data.m2, kind, int(now.year) - years), code, column)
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
        return t("no change in a year")
    text = i18n.localise(pattern.format(change))
    if pattern.endswith(" days"):
        text = text.removesuffix(" days")
        return t("{change} day in a year" if abs(round(change)) == 1 else "{change} days in a year", change=text)
    return t("{change} in a year", change=text)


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
                line={"color": colour, "width": 2.6, "dash": dash},
                hovertemplate="%{y:" + value_format + "}",
            )
    if not figure.data:
        st.caption(t("Nothing to draw for this choice."))
        return
    preliminary = frame[frame.preliminary].date
    if len(preliminary):
        figure.add_vrect(x0=preliminary.min(), x1=preliminary.max(), fillcolor=theme.colours()["grey"],
                         opacity=0.15, line_width=0)
    theme.plot(figure, height, hovermode="x unified", showlegend=len(figure.data) > 1,
               xaxis={"hoverformat": i18n.quarter_format()}, yaxis={"rangemode": "tozero"})
    if column == "price_per_m2":
        gaps = [name for code, name, _, _ in lines
                if (series := frame[frame.area_code == code][column]).notna().any() and series.isna().any()]
        # The source withholds a price below five sales, and leaves out a few more (74 area-quarters with five sales
        # or more, most of them preliminary, in December 2026); the chart says so instead of leaving a hole.
        if gaps:
            st.caption(t("A break in a line, or a lone dot, marks a quarter with no published price: the "
                         "source gives none where there were fewer than five sales, and leaves out a few "
                         "others. Affected here: {names}.",
                         names=", ".join(gaps)))


def _lines(data: Data, pick: "Selection", with_denmark: bool = True) -> list:
    """The lines of a chart: the chosen area, each area compared with it, then the country and/or the typical municipality."""
    return area_profile.compared_lines(data, pick, national=with_denmark)


def with_median(data: Data, frame: pd.DataFrame) -> pd.DataFrame:
    """The frame with one more area, the typical municipality: the middle figure of the municipalities each quarter."""
    towns = frame[frame.area_code.isin(data.towns)]
    if towns.empty:
        return frame
    middle = towns.groupby(["date", "year", "quarter"], as_index=False).agg(
        price_per_m2=("price_per_m2", "median"), sales=("sales", "median"), preliminary=("preliminary", "max"))
    middle["area_code"] = area_profile.MEDIAN
    return pd.concat([frame, middle], ignore_index=True)


def _period_control() -> str:
    return i18n.choose(
        st.radio, t("Period"), list(PERIODS), names=PERIODS.get, index=1, horizontal=True,
        key="from", persist_state="session", label_visibility="collapsed",
    )


def show(code: str) -> None:
    st.session_state["area"] = code


# --- Price -------------------------------------------------------------------------------

FEW_SALES = 20  # below this a quarter's price says little


def quarters(data: Data, kind: str) -> list[str]:
    """Every quarter with a price for this property type, newest first, as "2026 Q3"."""
    chosen = data.m2 if kind == housing.ALL_TYPES else data.m2[data.m2.property_code == kind]
    priced = chosen[chosen.price_per_m2.notna()]
    found = priced[["year", "quarter"]].drop_duplicates().sort_values(["year", "quarter"], ascending=False)
    return [f"{int(r.year)} Q{int(r.quarter)}" for r in found.itertuples()]


def _parts(key: str) -> tuple[int, int]:
    year, number = key.split(" Q")
    return int(year), int(number)


def at_quarter(data: Data, kind: str, key: str) -> pd.DataFrame:
    """Every area's figures in the quarter ``key``, shaped as ``data.latest[kind]``."""
    year, number = _parts(key)
    until = data.m2[data.m2.year * 4 + data.m2.quarter <= year * 4 + number]
    return market.latest(until, kind).set_index("area_code")


def filter_rows(view: str, shown: tuple[str, ...]) -> list[list[str]]:
    """The filters of a page in full rows. The chips of the compared areas take a row of their own: in a
    narrow column they stack into a tall box beside empty space."""
    first = [name for name in ("area", "type") if name in shown] + (["period"] if "period" in shown else [])
    if "vs" not in shown:
        return [first]
    if "type" in shown:
        return [first, ["vs"], ["ref"]]
    return [[*first, "ref"], ["vs"]]


NEWEST = "latest"


def periods(data: Data, first: int) -> list[str]:
    """What "Period" offers since ``first``: the newest figures, then each year before its quarters, newest
    first. A year is offered once all four of its quarters are out."""
    held = data.m2[data.m2.price_per_m2.notna() & (data.m2.year >= first)]
    found = sorted({(int(y), int(q)) for y, q in zip(held.year, held.quarter)}, reverse=True)
    offered = [NEWEST]
    for year, quarter in found:
        if quarter == 4:
            offered.append(str(year))
        offered.append(f"{year} Q{quarter}")
    return offered


def period_name(key: str) -> str:
    """A period as the reader reads it."""
    if key == NEWEST:
        return t("Latest")
    if " Q" in key:
        return i18n.quarter(*_parts(key))
    return t("{year}, whole year", year=key)


# Pages whose figures are yearly: the years their own table holds, what the choice changes there, and the
# help on the picker. "nature" offers it on its weather part only (nature.shows_weather).
_CARDS_HELP = mark("The cards and tables show this year. The charts show every year.")
YEARLY = {
    "homes": (lambda data: data.stock.year,
              mark("Showing {year}: the count on 1 January {year}. The charts show every year."), _CARDS_HELP),
    "tax": (lambda data: data.taxes.year,
            mark("Showing {year}: the rates of that year. The charts show every year."), _CARDS_HELP),
    "nature": (lambda data: data.weather.year,
               mark("Showing {year}: the weather of that year. The charts show every year."),
               mark("The cards show this year. The charts show every year, with this one shaded.")),
    "circular": (lambda data: data.waste.year[data.waste.year >= data.waste.year.min() + waste.YEARS - 1],
                 mark("Showing {year}: the chart averages the three years ending then. The table of every year and "
                      "the stability test do not change."),
                 mark("The chart shows the average of the three years ending in this year.")),
}


def offered_periods(data: Data, view: str) -> list[str]:
    """What "Period" offers on a page: quarters and whole years of prices, or the years of a yearly table."""
    if view in YEARLY:
        return [NEWEST, *(str(year) for year in sorted({int(y) for y in YEARLY[view][0](data)}, reverse=True))]
    return periods(data, context.HISTORY_FIRST if view == "profile" else int(data.m2.year.min()))


def at_period(data: Data, key: str) -> Data:
    """The data as they stood in a year or a quarter; ``now`` keeps the newest.

    Prices are those of the period. A measure with a yearly history takes its newest year up to then, and
    says which; one without keeps its newest figure, whose own period every card already gives.
    """
    if key == NEWEST:
        return data
    year = int(key[:4])
    if " Q" in key:
        latest = {kind: at_quarter(data, kind, key) for kind in housing.PROPERTY_TYPES}
    else:
        latest = {kind: market.yearly(data.m2, kind, year) for kind in housing.PROPERTY_TYPES}
    upto = data.history[data.history.year <= year]
    # One year for each measure, the same for every area, so that a rank compares like with like.
    newest = upto.groupby("indicator", observed=True).year.transform("max")
    known = upto[upto.year == newest].pivot(index="area_code", columns="indicator", values="value")
    years = upto.groupby("indicator", observed=True).year.max()
    facts, spans = data.facts.copy(), dict(data.periods)
    for measure in data.history.indicator.unique():
        if measure in facts:
            facts[measure] = known[measure].reindex(facts.index) if measure in known else float("nan")
            spans[measure] = str(int(years[measure])) if measure in years else ""
    return dataclasses.replace(data, latest=latest, facts=facts, periods=spans, now=data)


def period_control(data: Data, view: str, where) -> str:
    """The "Period" picker, drawn in the column ``where`` of the filter row."""
    offered = offered_periods(data, view)
    held = st.session_state.get("period", NEWEST)
    if held not in offered:  # chosen on another page: a yearly page keeps a quarter's year
        if view in YEARLY and held[:4] in offered:
            st.session_state["period"] = held[:4]
        else:
            del st.session_state["period"]
    yearly = view in YEARLY
    return i18n.choose(
        where.selectbox, t("Period"), offered, key="period", persist_state="session",
        names=lambda key: "Latest" if key == NEWEST else key,
        shown=(lambda key: t("Latest") if key == NEWEST else key) if yearly else period_name,
        help=t(YEARLY[view][2]) if yearly
        else t("The cards and tables show this year or quarter. The charts show every period."),
    )


def price_all(data: Data, pick: Selection) -> None:
    """The three property types side by side for the chosen area, each with its own published figures."""
    found = {kind: data.latest[kind] for kind in housing.PROPERTY_TYPES}
    when = next(iter(found.values())).iloc[0]
    name = data.names[pick.area]
    st.markdown("#### " + t("{kind} in {name}, {quarter}", kind=housing.kind_name(pick.kind), name=name,
                            quarter=quarter_of(when)))
    with st.container(horizontal=True, key="cards"):
        for kind, latest in found.items():
            change = _value(latest, pick.area, "change_1y")
            st.metric(t("{kind}, DKK per m²", kind=housing.kind_name(kind)),
                      _fmt(_value(latest, pick.area, "price_per_m2"), "{:,.0f}"), border=True, delta_color="off",
                      delta=None if change is None else t("{change} in a year", change=housing.signed(change, 1)))
    _types_table(data, pick, found, when)

    theme.section(t("Sale price per m², DKK"), "money", "trending_up")
    period = _period_control()
    fact = _period(data.m2[data.m2.area_code == pick.area], period)
    fact = fact.assign(area_code=fact.property_code)  # one line for each type, not for each area
    colour = theme.colours()
    lines = [(kind, housing.kind_name(kind), colour[tint], "solid")
             for kind, tint in zip(housing.PROPERTY_TYPES, ("area", "other", "third"))]
    chart(fact, "price_per_m2", lines, ",.0f", 360)
    st.caption(t("The shaded band marks the latest four quarters, which are preliminary. A gap is a quarter with "
                 "no published figure."))
    theme.section(t("Homes sold per quarter"), "people", "key")
    chart(fact[fact.year >= 2004], "sales", lines, ",.0f", 220)
    st.caption(t("No publisher gives one price for all three types, and an average of them would move with the mix "
                 "of sales, so they stand side by side. Choose one type for the postcode map, the official index "
                 "and the lines of the areas compared."))


def _types_table(data: Data, pick: Selection, found: dict[str, pd.DataFrame], when) -> None:
    """One row for each type, and for each area compared."""
    codes = [*pick.codes]
    if pick.national and "000" not in codes:
        codes.append("000")
    if pick.typical:
        codes.append(area_profile.MEDIAN)

    def figure(latest, code, column):
        if code != area_profile.MEDIAN:
            return _value(latest, code, column)
        known = [v for v in (_value(latest, town, column) for town in data.towns) if v is not None]
        return float(pd.Series(known).median()) if known else None

    def five(kind, latest, code):
        def of(town):
            return _percent(_value(latest, town, "price_per_m2"),
                            _years_back(data, town, kind, 5, "price_per_m2", when))

        if code != area_profile.MEDIAN:
            return of(code)
        known = [v for v in map(of, data.towns) if v is not None]
        return float(pd.Series(known).median()) if known else None

    rows = []
    for code in codes:
        place = t("Typical municipality") if code == area_profile.MEDIAN else data.names[code]
        for kind, latest in found.items():
            label = housing.kind_name(kind) + (f", {place}" if len(codes) > 1 else "")
            rows.append([label, figure(latest, code, "price_per_m2"), figure(latest, code, "change_1y"),
                         five(kind, latest, code), figure(latest, code, "sales"),
                         figure(latest, code, "days_on_market")])
    heads = [t("Property type"), t("Price per m², DKK"), t("Change in 1 year"), t("Change in 5 years"),
             t("Homes sold"), t("Days on market")]
    frame = pd.DataFrame(rows, columns=heads)
    frame[heads[1:]] = frame[heads[1:]].astype("float64")
    formats = dict(zip(heads[1:], ("%.0f", "%+.1f%%", "%+.0f%%", "%.0f", "%.0f")))
    (theme.phone_table if device.phone() else theme.table)(frame, formats)


def price(data: Data, pick: Selection) -> None:
    if pick.kind == housing.ALL_TYPES:
        price_all(data, pick)
        return
    newest = pick.period == NEWEST
    latest = data.latest[pick.kind]
    when = latest.iloc[0]
    kind = housing.kind_name(pick.kind)
    name = data.names[pick.area]
    now = _value(latest, pick.area, "price_per_m2")
    st.markdown("#### " + t("{kind} in {name}, {quarter}", kind=kind, name=name, quarter=quarter_of(when)))

    if now is None:
        count = _value(latest, pick.area, "sales")
        few = count is not None and count < 5
        if newest:
            why = (mark("No price per square metre is published for {kind} in {name} this quarter, because "
                        "there were fewer than five sales.") if few else
                   mark("No price per square metre is published for {kind} in {name} this quarter."))
        else:
            why = (mark("No price per square metre is published for {kind} in {name} in {quarter}, because "
                        "there were fewer than five sales.") if few else
                   mark("No price per square metre is published for {kind} in {name} in {quarter}."))
        st.warning(t(why, kind=kind.lower(), name=name, quarter=i18n.quarter(*_parts(pick.period)) if " Q" in pick.period else pick.period))
        wider = wider_with_price(data, pick.area, pick.kind) if newest else None
        if wider:
            st.button(t("Show {name} instead", name=data.names[wider]), on_click=show, args=(wider,))

    change = _value(latest, pick.area, "change_1y")
    national = _value(latest, "000", "price_per_m2")
    against = _percent(now, national)
    five = _percent(now, _years_back(data, pick.area, pick.kind, 5, "price_per_m2", when))
    sold = _value(latest, pick.area, "sales")
    # A preliminary quarter still lacks sales registered late, so its count is not set against a final one.
    sold_change = None if when.preliminary else _percent(sold, _years_back(data, pick.area, pick.kind, 1, "sales", when))
    days = _value(latest, pick.area, "days_on_market")
    days_before = _years_back(data, pick.area, pick.kind, 1, "days_on_market", when)
    with st.container(horizontal=True, key="cards"):
        # A rising price is good news to an owner and bad to a buyer, so it has no colour.
        st.metric(t("Price per m², DKK"), _fmt(now, "{:,.0f}"), border=True, delta_color="off",
                  delta=None if change is None else t("{change} in a year", change=housing.signed(change, 1)))
        st.metric(t("Homes sold"), _fmt(sold, "{:,.0f}"), border=True, delta_color="off",
                  delta=_yearly(sold_change, "{:+.0f}%"),
                  help=t("Not compared with a year earlier: a preliminary quarter still lacks sales registered "
                         "late.") if when.preliminary else None)
        st.metric(t("Days on market"), _fmt(days, "{:,.0f}"), border=True, delta_color="off",
                  delta=None if days is None or days_before is None
                  else _yearly(days - days_before, "{:+.0f} days"))
        if pick.area == "000":
            st.metric(t("Price change over 5 years"), _fmt(five, "{:+.0f}%"), border=True)
        else:
            st.metric(t("All Denmark, DKK per m²"), _fmt(national, "{:,.0f}"), border=True,
                      delta_color="off", delta_arrow="off",
                      delta=None if against is None else
                      t("this area: {times:.1f} times as high", times=now / national) if against >= 100 else
                      t("this area: {gap:.0f}% higher" if against >= 0 else "this area: {gap:.0f}% lower",
                        gap=abs(against)))

    if now is not None and change is not None:
        values = {"kind": kind, "name": name, "now": now, "change": abs(change)}
        if round(change, 1) == 0:
            words = t("{kind} in {name} sold for DKK {now:,.0f} per m², the same as a year earlier", **values)
        elif change > 0:
            words = t("{kind} in {name} sold for DKK {now:,.0f} per m², {change:.1f}% more than a year earlier",
                      **values)
        else:
            words = t("{kind} in {name} sold for DKK {now:,.0f} per m², {change:.1f}% less than a year earlier",
                      **values)
        if pick.area != "000" and against is not None:
            if against >= 100:
                words += t(" and {times:.1f} times the Danish average", times=now / national)
            elif against > 0:
                words += t(" and {gap:.0f}% above the Danish average", gap=abs(against))
            else:
                words += t(" and {gap:.0f}% below the Danish average", gap=abs(against))
        if five is not None:
            if newest:
                over = (mark(". Over five years the price has increased by {gap:.0f}%") if five > 0
                        else mark(". Over five years the price has decreased by {gap:.0f}%"))
            else:
                over = (mark(". Over the five years before, the price increased by {gap:.0f}%") if five > 0
                        else mark(". Over the five years before, the price decreased by {gap:.0f}%"))
            words += t(over, gap=abs(five))
        st.markdown(words + ".")
        if sold is not None and sold < FEW_SALES:
            if newest:
                few = mark("Only {sold:.0f} {kind} were sold here this quarter, so a single unusual "
                           "sale can move the price a lot.")
            elif " Q" in pick.period:
                few = mark("Only {sold:.0f} {kind} were sold here in that quarter, so a single unusual "
                           "sale can move the price a lot.")
            else:
                few = mark("Only {sold:.0f} {kind} were sold here in that year, so a single unusual "
                           "sale can move the price a lot.")
            st.caption(t(few, sold=sold, kind=kind.lower()))

    if pick.others or pick.typical:
        side_by_side(data, pick, latest)

    theme.section(t("Sale price per m², DKK"), "money", "trending_up")
    period = _period_control()
    chosen = with_median(data, _period(data.m2[data.m2.property_code == pick.kind], period))
    lines = _lines(data, pick)
    for code, label, *_ in lines:
        if chosen[chosen.area_code == code].price_per_m2.isna().all():
            st.caption(t("No price is published for {name} in this period.", name=label))
    chart(chosen, "price_per_m2", lines, ",.0f", 360)
    st.caption(t(
        "The shaded band marks the latest four quarters, which are preliminary. A gap is a quarter with "
        "no published figure.") + (t(" Figures before 2004 use another method.") if period == "1992" else "")
    )

    by_postcode.draw(data, pick)

    theme.section(t("Homes sold per quarter"), "people", "key")
    chart(chosen[chosen.year >= 2004], "sales",
          _lines(data, pick, with_denmark=False), ",.0f", 220)
    if period == "1992":
        st.caption(t("Sales are published from 2004."))
    with st.expander(t("The official price index and average price (Statistics Denmark)")):
        official(data, pick)


def side_by_side(data: Data, pick: Selection, latest: pd.DataFrame) -> None:
    when = latest.iloc[0]
    codes = [*pick.codes]
    if pick.national and "000" not in codes:
        codes.append("000")
    if pick.typical:
        codes.append(area_profile.MEDIAN)
    names = {**{c: data.names[c] for c in codes if c != area_profile.MEDIAN}, area_profile.MEDIAN: t("Typical municipality")}

    def five(code):
        return _percent(_value(latest, code, "price_per_m2"), _years_back(data, code, pick.kind, 5, "price_per_m2", when))

    def middle(column, function=None):
        """The typical municipality's figure: the middle one of all municipalities (a figure each lacks is left out)."""
        found = [(function or (lambda c: _value(latest, c, column)))(c) for c in data.towns]
        found = [v for v in found if v is not None]
        return float(pd.Series(found).median()) if found else None

    def of(code, column, function=None):
        if code == area_profile.MEDIAN:
            return middle(column, function)
        return function(code) if function else _value(latest, code, column)

    rows = [
        (t("Price per m², DKK"), lambda c: _fmt(of(c, "price_per_m2"), "{:,.0f}")),
        (t("Change in 1 year"), lambda c: _fmt(of(c, "change_1y"), "{:+.1f}%")),
        (t("Change in 5 years"), lambda c: _fmt(of(c, "five", five), "{:+.0f}%")),
        (t("Homes sold"), lambda c: _fmt(of(c, "sales"), "{:,.0f}")),
        (t("Days on market"), lambda c: _fmt(of(c, "days_on_market"), "{:,.0f}")),
    ]
    if device.phone():  # six columns do not fit a phone: every area is a row, so all of them stay in view
        theme.phone_table(pd.DataFrame([[names[c], *(cell(c) for _, cell in rows)] for c in codes],
                                       columns=[t("Area"), *(label for label, _ in rows)]))
        return
    table = ["| | " + " | ".join(names[c] for c in codes) + " |",
             "|:---|" + "---:|" * len(codes)]
    table += ["| " + " | ".join([label, *(cell(c) for c in codes)]) + " |" for label, cell in rows]
    st.markdown("\n".join(table))


# --- Official index ----------------------------------------------------------------------


def official(data: Data, pick: Selection) -> None:
    kind = housing.kind_name(pick.kind)
    # Statistics Denmark stops at the province, so a municipality is shown as its province.
    wider = lambda code: data.provinces[code] if data.levels[code] == "municipality" else code
    area = wider(pick.area)
    others = list(dict.fromkeys(wider(o) for o in pick.others))
    names = {code: i18n.translated(name) for code, name in zip(data.areas.area_code, data.areas.area_name)}
    fact = data.index[data.index.property_code == pick.kind]
    order = fact.year * 4 + fact.quarter
    latest = fact[order == order.max()].set_index("area_code")
    when = latest.iloc[0]

    st.markdown("**" + t("{kind} in {name}, {quarter}", kind=kind, name=names[area], quarter=quarter_of(when)) + "**")
    if area != pick.area:
        st.caption(t(
            "Statistics Denmark publishes no figures for individual municipalities, so this is "
            "{area}, which includes {name}.", area=names[area], name=data.names[pick.area],
        ))
    for code in pick.others:
        if wider(code) == area:
            st.caption(t(
                "{name} is in the same area, so there is nothing to compare here. "
                "The figures above compare the two.", name=data.names[code],
            ))
        elif wider(code) != code:
            st.caption(t(
                "For the comparison, {name} is shown as {area}.", name=data.names[code], area=names[wider(code)],
            ))
    before = fact[order == order.max() - 4].set_index("area_code")
    average = _value(latest, area, "avg_price_dkk_million")
    average_change = _percent(average, _value(before, area, "avg_price_dkk_million"))
    yearly = _value(latest, area, "yoy_change_pct")
    if _value(latest, area, "price_index") is None and average is None:
        st.warning(t("Statistics Denmark publishes no figures for {kind} in {name}.",
                     kind=kind.lower(), name=names[area]))
    with st.container(horizontal=True, key="cards_official"):
        st.metric(t("Price index (2022 = 100)"), _fmt(_value(latest, area, "price_index"), "{:.1f}"),
                  border=True, delta_color="off",
                  delta=None if yearly is None else t("{change} in a year", change=housing.signed(yearly, 1)))
        st.metric(t("Average price, DKK million"), _fmt(average, "{:.2f}"), border=True, delta_color="off",
                  delta=None if average_change is None
                  else t("{change} in a year", change=housing.signed(average_change, 1)))
        st.metric(t("Sales behind the average"), _fmt(_value(latest, area, "sales_in_price"), "{:,.0f}"),
                  border=True)

    measure = i18n.choose(
        st.radio, t("Chart shows"), list(MEASURES), names=lambda k: MEASURES[k][0], horizontal=True,
        key="measure", persist_state="session",
    )
    _, column, value_format, title = MEASURES[measure]
    st.markdown(f"**{t(title)}**")
    colour = theme.colours()
    lines = [(area, names[area], colour["area"], "solid")]
    for place, code in enumerate(c for c in others if c != area):
        shade, dash, _ = theme.compared(place)
        lines.append((code, names[code], shade, dash))
    if pick.national and "000" not in (area, *others):
        lines.append(("000", names["000"], colour["grey"], "dot"))
    chart(_period(fact, st.session_state.get("from", "2004")), column, lines, value_format, 320)
    st.caption(t(
        "The shaded band marks the latest four quarters, which are preliminary. Use the index to follow how "
        "prices have moved; the average also depends on which homes were sold."
    ))

    marks = {area: "area", **{code: "other" for code in others}}
    listed = latest.reindex(list(names))
    frame = pd.DataFrame({
        t("Area"): [names[c] for c in listed.index],
        t("Index"): listed.price_index.to_numpy(),
        t("1 year, %"): listed.yoy_change_pct.to_numpy(),
        t("DKK million"): listed.avg_price_dkk_million.to_numpy(),
        t("Sales"): listed.sales_in_price.to_numpy(),
    })
    st.markdown("**" + t("All areas, latest quarter") + "**")
    st.caption(theme.hint(mark("Click a column heading to sort. The areas you chose are shaded."), mark("The areas you chose are shaded.")))
    theme.table(frame, {t("Index"): "%.1f", t("1 year, %"): "%+.1f", t("DKK million"): "%.2f", t("Sales"): "%d"},
                shade={i: marks[c] for i, c in enumerate(listed.index) if c in marks})


def overdue(data: Data, today: dt.date) -> bool:
    """True when either publisher's newer quarter should have been out long ago."""
    for fact in (data.m2, data.index):
        quarter = int((fact.year * 4 + fact.quarter - 1).max())
        year, month = quarter // 4, quarter % 4 * 3 + 3
        end = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
        if (today - end).days > OVERDUE_DAYS:
            return True
    return False


def _day(text: str) -> str:
    return i18n.day(text)


def latest_quarter(data: Data) -> str:
    """The newest quarter with a price per square metre, such as "2026 Q2"."""
    number = int((data.m2.year * 4 + data.m2.quarter - 1)[data.m2.price_per_m2.notna()].max())
    return i18n.quarter(number // 4, number % 4 + 1)


def header(data: Data) -> None:
    i18n.switch()
    open_page = st.session_state.get("view") or view_of(st.query_params.get("view", "")) or "price"
    theme.hero(
        t("A multidimensional data-based outlook on Danish municipalities"),
        t("Social, environmental and economic measures for every municipality, with trends where the figures allow."),
        (t("{count} municipalities", count=len(data.towns)), t("{count} measures", count=len(context.INDICATORS)),
         t("Prices since {year}", year=int(data.m2.year.min())),
         t("Other trends since {year}", year=context.HISTORY_FIRST), t("Data updated {day}", day=_day(data.newest))),
        compact=open_page != "price",
    )


def footer(data: Data) -> None:
    if overdue(data, dt.date.today()):
        st.info(t("A newer quarter should be out by now, so these figures may be out of date."))
    theme.footer(
        t("Finans Danmark, Boligmarkedsstatistikken (released {released}); Statistics "
          "Denmark (updated {updated}); Danmarks Nationalbank; DMI; Energinet "
          "([www.energidataservice.dk](https://www.energidataservice.dk)); maps from Danmarks Miljøportal and OpenStreetMap "
          "contributors.", released=_day(data.released), updated=_day(data.statbank)),
        VIEWS["sources"],
    )
