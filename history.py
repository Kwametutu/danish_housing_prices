"""The area measures year by year: area_code, indicator, year, value.

Each measure is worked out as in ``context.area_indicators``, one year at a time, from the
same tables asked for several years (``context.HISTORY_WHEN``). Where the headline figure
averages several periods (unemployment, injuries, weather) the yearly figure is the one
year, so a reader sees the swings the average hides. Sports facilities have no history: the
publisher adds and drops categories from year to year, so a total is not comparable across years.
"""

import pandas as pd

import context
import social
import vital
import weather

FACT = "fact_area_history.csv"
COLUMNS = ["area_code", "indicator", "year", "value"]
FEWEST_YEARS = {"women_elected": 3}  # an election every four years: 2017, 2021 and 2025
AGREE = (0.9, 1.1)  # the median of the newest year over the published figure


def _wide(frame: pd.DataFrame, **chosen) -> pd.DataFrame:
    """Area by period, the figure for the rows matching ``chosen``."""
    return pd.DataFrame({tid: context._by_area(part, **chosen) for tid, part in frame.groupby("TID")})


def _by_year(wide: pd.DataFrame) -> pd.DataFrame:
    return wide.rename(columns=lambda c: int(str(c)[:4]))


def _summed(frame: pd.DataFrame, periods: int, **chosen) -> pd.DataFrame:
    """Area by year: the total of a year's quarters (or months); a year short of any is left out."""
    frame = frame.assign(YEAR=frame.TID.str[:4])
    whole = frame.groupby("YEAR").TID.nunique()
    return pd.DataFrame({
        int(year): context._by_area(frame[frame.YEAR == year], **chosen)
        for year in whole[whole == periods].index})


def _read(raw: dict[str, str], name: str) -> pd.DataFrame:
    return context._read(raw, context.HISTORY_PREFIX + name)


def _by_window_end(wide: pd.DataFrame) -> pd.DataFrame:
    """A five-year window ("2012:2016") is named by its last year, so that it sits with that year's figures."""
    return wide.rename(columns=lambda c: int(str(c)[-4:]))


# Measures that have no year-by-year history, and why. A new measure is either given a history
# (``measures`` and ``context.HISTORY_WHEN``) or put here; a test fails until one has been done.
NO_HISTORY = {
    "population_growth": "a five-year change of the population, which the history shows itself",
    "population_forecast": "a forecast, not a past year",
    "old_homes": "the building register's stock on one date, with no yearly series asked for",
    "sports": "Statistics Denmark adds and drops facility categories from year to year",
    "nursery_ratio": "published for three years only", "kindergarten_ratio": "published for three years only",
    "gp_distance": "one survey year", "daycare_distance": "one map, not a series",
    "school_distance": "one map, not a series",
    "nature": "a map layer of one year", "forest": "a map layer of one year",
    "natura": "a map layer of one year", "preserved": "a map layer of one year",
    "bathing": "one season's water quality", "pm25": "modelled for one year",
    "sea_flood": "a flood map, not a series",
    "solar_power": "capacity at one date", "wind_power": "capacity at one date",
    "election_turnout": "one election, every fourth year",
    "sealed_land": "a land-cover map of one year", "intensive_farmland": "a land-cover map of one year",
    "green_per_resident": "a land-cover map of one year",
    "protected_nature": "a register as it stands now, which the municipalities revise",
    "no2": "modelled for one year", "pm10": "modelled for one year", "n_deposition": "modelled for one year",
}


def measures(raw: dict[str, str], areas: list[str]) -> dict[str, pd.DataFrame]:
    """Each measure as a table of area by year."""
    ages = _read(raw, "folk1a_ages.csv")
    years = pd.to_numeric(ages.ALDER, errors="coerce")
    people = _by_year(_wide(ages, ALDER="IALT"))

    def share(rows) -> pd.DataFrame:
        part = ages[rows]
        return _by_year(_wide(part, ALDER=part.ALDER.unique().tolist())) / people * 100

    def per(count: pd.DataFrame, many: int) -> pd.DataFrame:
        return count / people.reindex(columns=count.columns) * many

    education = _read(raw, "hfudd11.csv")
    heating = _read(raw, "bol102_heating.csv")
    injuries = _read(raw, "uheldk1.csv")
    cars = _read(raw, "bil710.csv")
    quarters = context._read(raw, "folk1a_quarters.csv")
    january = _by_year(_wide(quarters[quarters.TID.str.endswith("K1")], ALDER="IALT"))
    tax = context._read(raw, "pskat.csv")
    found = {
        "population": people,
        "under_18": share(years < 18),
        "over_65": share(years >= 65),
        "income": _by_year(_wide(_read(raw, "indkp106.csv"))),
        "unemployment": _summed(_read(raw, "aup01.csv"), 12) / 12,
        "municipal_tax": _by_year(_wide(tax, SKATPCT="KOM")),
        "land_tax": _by_year(_wide(tax, SKATPCT="GRUND")),
        "higher_education": (_by_year(_wide(education, HFUDD=context.HIGHER))
                             / _by_year(_wide(education, HFUDD="TOT")) * 100),
        "net_moves": per(_by_year(_wide(_read(raw, "bev107.csv"))), 1000),
        "commute": _by_year(_wide(_read(raw, "afstb4.csv"))),
        "crime": per(_summed(_read(raw, "straf11.csv"), 4, OVERTRÆD="TOT").apply(context.placed), 1000),
        "burglary": per(_summed(_read(raw, "straf11.csv"), 4, OVERTRÆD="1320").apply(context.placed), 1000),
        "class_size": _by_year(_wide(_read(raw, "kvotien.csv"))),
        "jobs": per(_by_year(_wide(_read(raw, "erhv2.csv"))), 100),
        "new_homes": per(_summed(_read(raw, "bygv33.csv"), 4), 1000),
        "forced_sales": per(_by_year(_wide(_read(raw, "tvang3.csv"))), 10_000),
        "home_value_house": _by_year(_wide(_read(raw, "ejdfoe1.csv"), EJENTYP="A")) / 1000,
        "home_value_flat": _by_year(_wide(_read(raw, "ejdfoe1.csv"), EJENTYP="B")) / 1000,
        "electric_cars": (_by_year(_wide(cars, DRIV="20225")) / _by_year(_wide(cars, DRIV="20200")) * 100),
        "broadband": _by_year(_wide(_read(raw, "laby51.csv"))),
        "district_heating": (_by_year(_wide(heating, OPVARMNING="FJ"))
                             / _by_year(_wide(heating)) * 100),
        "oil_gas_heating": (_by_year(_wide(heating, OPVARMNING=["CO", "CN"]))
                            / _by_year(_wide(heating)) * 100),
        "nursing_wait": _by_year(_wide(_read(raw, "aed16.csv"))),
        "heat_pumps": (_by_year(_wide(heating, OPVARMNING="VP")) / _by_year(_wide(heating)) * 100),
        # Cars are counted on 1 January, so they are set against the residents of that day (the first quarter).
        "car_density": _by_year(_wide(cars, DRIV="20200")) / january.reindex(columns=_by_year(_wide(cars)).columns) * 1000,
        "relative_poverty": _by_year(_wide(_read(raw, "laby07.csv"))),
        # Each figure pools five years, so one year overlaps the four before it: read the direction, not a year.
        "life_expectancy": _by_window_end(_wide(_read(raw, "hisbk.csv"))),
    }
    # Births, deaths, fertility and young people outside work and school, each pooled over three years.
    found |= vital.yearly(
        {"births": _read(raw, "bev107_vital.csv"), "deaths": _read(raw, "fod207.csv"),
         "fertility": _read(raw, "fod407.csv"), "neet": _read(raw, "neet4.csv")},
        _read(raw, "folk1a_ages.csv"), int(context._read(raw, "fod207.csv").TID.max()))
    found |= social.yearly(
        {"employment": _read(raw, "ras200.csv"), "income_sex": _read(raw, "indkp106_sex.csv"),
         "women": _read(raw, "ligedi2.csv"), "cash": _read(raw, "ky044.csv"),
         "negative_wealth": _read(raw, "laby14.csv"), "wealth": _read(raw, "laby11.csv"),
         "support": _read(raw, "bu43.csv"), "immigrants": _read(raw, "indoph1.csv")}, ages)
    # The headline is the average of the latest three years, so a year is the average of its own
    # and the two before it; a year with fewer than three behind it is left out.
    count = per(_by_year(_wide(injuries)), 1000)
    found["road_injuries"] = count.T.rolling(3).mean().T
    return found


def build(raw: dict[str, str], areas: list[str]) -> pd.DataFrame:
    """Every measure by area and year since ``context.HISTORY_FIRST``, as a long table."""
    tables = measures(raw, areas)
    stock = context.home_stock(raw, areas)
    for year in sorted(set(stock.year)):
        for key, values in context.home_shares(stock, year).items():
            tables.setdefault(key, {})[year] = values
    tables = {key: pd.DataFrame(value) if isinstance(value, dict) else value
              for key, value in tables.items()}
    weather_years = weather.yearly(raw)
    for key, part in weather_years.groupby("measure"):
        tables[key] = part.pivot(index="area_code", columns="year", values="value")
    rows = []
    for indicator in context.INDICATORS:
        wide = tables.get(indicator.key)
        if wide is None:
            continue
        wide = wide.reindex(areas)
        wide = wide.loc[:, [c for c in wide.columns if c >= context.HISTORY_FIRST]]
        values = wide.stack().rename("value").reset_index()
        values.columns = ["area_code", "year", "value"]
        values = values.dropna()
        # StatBank writes 0 where a figure does not apply (see context.NEVER_ZERO).
        if indicator.key in context.NEVER_ZERO:
            values = values[values.value > 0]
        rows.append(values.assign(indicator=indicator.key))
    table = pd.concat(rows, ignore_index=True)[COLUMNS]
    table["year"] = table.year.astype(int)
    table["value"] = table.value.astype(float).round(3)
    return table.sort_values(["indicator", "area_code", "year"], ignore_index=True)


def check(history: pd.DataFrame, areas: pd.DataFrame, municipalities: set[str]) -> None:
    """Refuse a history that is lost, repeated, out of range or at odds with the headline figures."""
    if list(history.columns) != COLUMNS:
        raise context.Bad(f"{FACT} has the columns {', '.join(history.columns)}")
    if history.duplicated(["area_code", "indicator", "year"]).any():
        raise context.Bad(f"{FACT} gives a figure twice")
    by_key = context.BY_KEY
    unknown = set(history.indicator) - set(by_key)
    if unknown:
        raise context.Bad(f"{FACT} holds an unknown measure: {sorted(unknown)[0]}")
    for key, part in history.groupby("indicator"):
        i = by_key[key]
        if len(municipalities & set(part.area_code)) < i.covers * len(municipalities) * 0.9:
            raise context.Bad(f"{key}: history for only {len(municipalities & set(part.area_code))} "
                              f"of {len(municipalities)} municipalities")
        if part.year.nunique() < FEWEST_YEARS.get(key, 4):
            raise context.Bad(f"{key}: history of only {part.year.nunique()} years")
        # Earlier years may lie beyond today's bounds: fewer electric cars, smaller incomes.
        low = 0 if key in ("electric_cars", "frost_days") else i.low * 0.5 if i.low > 0 else i.low * 2
        bad = part[(part.value < low) | (part.value > i.high * 2)]
        if len(bad):
            raise context.Bad(f"{key}: {bad.value.iloc[0]} for area {bad.area_code.iloc[0]} in "
                              f"{bad.year.iloc[0]} is outside {low} to {i.high * 2}")
    # The newest year must be the figure on the page, where both are for the same period.
    for key, part in history.groupby("indicator"):
        fact = areas[areas.indicator == key]
        if fact.empty or not fact.period.str.fullmatch(r"\d{4}").all():
            continue
        year = int(fact.period.iloc[0])
        here = part[part.year == year].merge(fact, on="area_code", suffixes=("", "_page"))
        if len(here) < 20:
            continue
        ratio = float((here.value / here.value_page.where(here.value_page > 0)).median())
        if not AGREE[0] <= ratio <= AGREE[1]:
            raise context.Bad(f"{key}: the history for {year} is {ratio:.2f} times the published figure")
    population = history[history.indicator == "population"]
    newest = areas[areas.indicator == "population"].period.iloc[0][:4]
    if population.year.max() < int(newest):
        raise context.Bad(f"the history of population ends in {population.year.max()}, "
                          f"before the published {newest}")


def check_newest(raw: dict[str, str]) -> None:
    """A history file reaches the newest period of the file it repeats the question of.

    A window that starts at the first period cannot tell by its length that the newest
    quarter or month is missing, so it is held against the headline file asked at once.
    """
    import io
    for name, when in context.HISTORY_WHEN.items():
        if when == [context.EVERY_K4]:
            continue  # one quarter a year: history.check ties it to the published year
        held, headline = f"{context.HISTORY_PREFIX}{name}", raw.get(name)
        if headline is None or held not in raw:
            continue
        ends = []
        for text in (raw[held], headline):
            frame = pd.read_csv(io.StringIO(text.lstrip("\ufeff")), sep=";", dtype=str, usecols=["TID"])
            ends.append(frame.TID.max())
        if ends[0] < ends[1]:
            raise context.Bad(f"{held} ends in {ends[0]}, before the newest period {ends[1]} of {name}")


def compare(held: pd.DataFrame, history: pd.DataFrame, accept: bool = False,
            accept_trim: bool | None = None) -> pd.DataFrame:
    """A year that has been published does not vanish or change much; return what changed.

    ``accept_trim`` (default: the value of ``accept``) allows published figures to be gone;
    ``accept`` allows a measure to have been rewritten. Figures that are gone are returned
    with an empty new value, so that they reach ``revisions.csv``.
    """
    accept_trim = accept if accept_trim is None else accept_trim
    both = held.merge(history, on=["area_code", "indicator", "year"], how="left", suffixes=("_old", ""))
    both = both[both.indicator.isin(context.BY_KEY)]
    gone = both[both.value.isna()]
    if len(gone) and not accept_trim:
        first = gone.iloc[0]
        raise context.Bad(f"{len(gone)} published yearly figures are now missing, e.g. "
                          f"{first.indicator} for area {first.area_code} in {first.year}. If "
                          "the window of the history moved on, run again with --accept-trimmed-history")
    changed = both.dropna(subset=["value"])
    changed = changed[(changed.value - changed.value_old).abs() > 0.005]
    # One measure rewritten across the board is a changed unit or definition, not a correction.
    rewritten = changed.groupby("indicator").size() / both.groupby("indicator").size()
    if (rewritten.dropna() > 0.5).any() and not accept:
        key = rewritten.idxmax()
        raise context.Bad(f"{key}: more than half of the published yearly figures have changed")
    listed = pd.concat([changed, gone])
    return context._revisions(FACT, zip(
        listed.area_code, listed.year.astype(str), listed.indicator,
        listed.value_old, listed.value))
