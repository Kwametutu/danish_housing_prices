"""Births, deaths, fertility and young people outside work and school, for every municipality.

Four tables (BEV107, FOD207, FOD407, NEET4), each asked for three years at a time, and the
population by age (FOLK1A). A small municipality has few births and deaths, so every figure here
is pooled over three years: the year named and the two before it. The pooled figure of the newest
year is the headline; the same rule applied to every earlier year is the history, so the two agree.

- **Births a year** per 1,000 residents: the births of the three years over the residents of the
  same three years (population on 1 October).
- **Deaths, adjusted for age**, per 1,000 residents of every age, and **deaths before 70**, per
  100,000 residents aged 30 to 69. A municipality with many old residents has more deaths than one
  with young families whatever its health, so each rate is the age-specific death rate of every
  ten-year band weighted by the age structure of the whole country in the newest year (direct
  standardisation). The same standard is used for every year, so a change over time is a change in
  the death rates, not in the age of the country.
- **Fertility**: the average of the total fertility rate of the three years, in children a woman
  has over her life if each age keeps the year's birth rate.
- **Young people outside work and education**: people aged 16 to 29 who are neither employed nor
  in education, as a share of all of that age, over the three years.

A rate that cannot be worked out because a figure is missing in any of the three years is left
missing, never zero.
"""

import pandas as pd

import context

POOL = 3
TEN_YEARS = [(0, 9), (10, 19), (20, 29), (30, 39), (40, 49), (50, 59), (60, 69), (70, 79), (80, 150)]
PREMATURE = [(30, 39), (40, 49), (50, 59), (60, 69)]
DENMARK = "000"


def _wide(frame: pd.DataFrame, **chosen) -> pd.DataFrame:
    """Area by year: the figure for the rows matching ``chosen``, summed over the other columns."""
    return pd.DataFrame({int(tid[:4]): context._by_area(part, **chosen) for tid, part in frame.groupby("TID")})


def rate(count: pd.DataFrame, base: pd.DataFrame, many: float) -> pd.DataFrame:
    """The pooled rate: the window's count over the window's base, times ``many``.

    ``count`` and ``base`` are area by year. A year without all of its window in both is left out;
    an area without a figure in any year of the window, or with a base of nothing, has none.
    """
    base = base.reindex(index=count.index, columns=sorted(set(base.columns)))
    out = {}
    for year in sorted(count.columns):
        window = [year - k for k in range(POOL)]
        if not all(w in count.columns and w in base.columns for w in window):
            continue
        c, b = count[window], base[window]
        ok = c.notna().all(axis=1) & b.notna().all(axis=1) & (b.sum(axis=1) > 0)
        out[year] = (c.sum(axis=1) / b.sum(axis=1).where(b.sum(axis=1) > 0) * many).where(ok)
    return pd.DataFrame(out)


def mean_of_years(wide: pd.DataFrame) -> pd.DataFrame:
    """The average of a year and the two before it; an area missing any of them has none."""
    out = {}
    for year in sorted(wide.columns):
        window = [year - k for k in range(POOL)]
        if all(w in wide.columns for w in window):
            part = wide[window]
            out[year] = part.mean(axis=1).where(part.notna().all(axis=1))
    return pd.DataFrame(out)


def _ages(frame: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(frame.ALDER.str.rstrip("-"), errors="coerce")  # "99-" is 99 and over


def adjusted(deaths: pd.DataFrame, ages: pd.DataFrame, bands: list[tuple[int, int]],
             standard: int, many: float) -> pd.DataFrame:
    """Age-adjusted death rate by area and year: each band's pooled rate weighted by the country's
    population in that band in the year ``standard``.
    """
    weights, rates = {}, {}
    dead_age, live_age = _ages(deaths), _ages(ages)
    for low, high in bands:
        count = _wide(deaths[(dead_age >= low) & (dead_age <= high)])
        people = _wide(ages[(live_age >= low) & (live_age <= high)])
        if DENMARK not in people.index or standard not in people.columns:
            raise context.Bad(f"the population aged {low}-{high} has no figure for Denmark in {standard}")
        weights[(low, high)] = float(people.loc[DENMARK, standard])
        rates[(low, high)] = rate(count, people, 1)
    total = sum(weights.values())
    years = sorted(set.intersection(*(set(r.columns) for r in rates.values())))
    out = {}
    for year in years:
        parts = pd.DataFrame({band: rates[band][year] * weights[band] / total for band in bands})
        out[year] = parts.sum(axis=1, min_count=len(bands)) * many
    return pd.DataFrame(out)


def measures(births: pd.DataFrame, deaths: pd.DataFrame, fertility: pd.DataFrame,
             neet: pd.DataFrame, ages: pd.DataFrame, standard: int) -> dict[str, pd.DataFrame]:
    """Every measure as area by year, each year pooled with the two before it."""
    people = _wide(ages[ages.ALDER == "IALT"])
    born = _wide(births, BEVÆGELSE="B02")
    # The table lists the municipalities and no total: the country is the sum of them, where all are there.
    if DENMARK not in born.index and born.notna().all(axis=None):
        born.loc[DENMARK] = born.sum()
    return {
        "birth_rate": rate(born, people, 1000),
        "death_rate": adjusted(deaths, ages, TEN_YEARS, standard, 1000),
        "premature_deaths": adjusted(deaths, ages, PREMATURE, standard, 100_000),
        "fertility": mean_of_years(_wide(fertility)) / 1000,
        "neet": rate(_wide(neet, STATUSNEET="10"), _wide(neet, STATUSNEET="00"), 100),
    }


def latest(frames: dict[str, pd.DataFrame], ages: pd.DataFrame) -> dict[str, pd.Series]:
    """The newest year of every measure, from the three years asked for as the headline."""
    standard = int(frames["deaths"].TID.max())
    found = measures(frames["births"], frames["deaths"], frames["fertility"], frames["neet"], ages, standard)
    newest = {"birth_rate": standard, "death_rate": standard, "premature_deaths": standard,
              "fertility": int(frames["fertility"].TID.max()), "neet": int(frames["neet"].TID.max())}
    return {key: table[newest[key]] for key, table in found.items() if newest[key] in table.columns}


def yearly(frames: dict[str, pd.DataFrame], ages: pd.DataFrame, standard: int) -> dict[str, pd.DataFrame]:
    """Every year of every measure that has a full window behind it."""
    return measures(frames["births"], frames["deaths"], frames["fertility"], frames["neet"], ages, standard)
