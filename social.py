"""Work, gender, benefits, wealth, children and immigrants for every municipality.

Eight tables of Statistics Denmark, each a figure the publisher already states per municipality, so
nothing here is modelled; ``measures`` only divides, subtracts or picks the right rows, in one place
for both the newest figure (``context.area_indicators``) and the year-by-year history
(``history.measures``), so the two cannot disagree.

- **Employment rate** (RAS200): people aged 16-64 in work at the end of November, per cent.
- **Gap between men's and women's employment rates** (RAS200): the difference in percentage points,
  taken without its sign, because a municipality where women are far ahead is as far from parity as
  one where men are.
- **Gap between men's and women's income** (INDKP106): the difference in average disposable income
  between men and women, as a share of men's, taken without its sign.
- **Women among the elected** (LIGEDI2): the women's share of the municipal councillors elected, in the
  election years 2017, 2021 and 2025.
- **Cash benefits** (KY044): persons on cash benefits for a whole year, per 1,000 residents aged 17-64.
- **Negative net wealth** (LABY14): the share of residents aged 18 or over whose debts exceed their assets.
- **Median net wealth** (LABY11): the age-standardised median, in thousand DKK.
- **Children and young people with support** (BU43): the share of those aged 0-17 who receive support
  as disadvantaged children and young people, on 31 December.
- **Immigrants** (INDOPH1): residents born abroad of parents who are not Danish citizens, on 1 January, as
  a share of the population on 1 October of the year before (so that the year named is the year the
  figure describes).

A figure that cannot be worked out because a part is missing is left missing, never zero.
"""

import pandas as pd

ADULTS = (17, 64)
KEYS = ("employment_rate", "gender_employment_gap", "gender_income_gap", "women_elected", "cash_benefit_share",
        "negative_wealth", "median_wealth", "children_support", "immigrants")
# Which table each measure is read from, for the period it reports.
SOURCE = {"employment_rate": "employment", "gender_employment_gap": "employment",
          "gender_income_gap": "income_sex", "women_elected": "women", "cash_benefit_share": "cash",
          "negative_wealth": "negative_wealth", "median_wealth": "wealth", "children_support": "support",
          "immigrants": "immigrants"}


def _area(frame: pd.DataFrame) -> str:
    return next(c for c in ("OMRÅDE", "KOMMUNEDK", "KOMGRP", "KOMK") if c in frame.columns)


def wide(frame: pd.DataFrame, **chosen) -> pd.DataFrame:
    """Area by year for the rows matching ``chosen``; an area with a part missing has no figure."""
    for column, wanted in chosen.items():
        wanted = [wanted] if isinstance(wanted, str) else wanted
        frame = frame[frame[column].isin(wanted)]
    area = _area(frame)
    out = {}
    for tid, part in frame.groupby("TID"):
        grouped = part.groupby(area).value
        out[int(str(tid)[:4])] = grouped.sum(min_count=1).where(grouped.count() == grouped.size())
    return pd.DataFrame(out)


def adults(ages: pd.DataFrame) -> pd.DataFrame:
    """Residents aged 17-64 on 1 October, area by year."""
    years = pd.to_numeric(ages.ALDER, errors="coerce")
    part = ages[(years >= ADULTS[0]) & (years <= ADULTS[1])]
    return wide(part, ALDER=part.ALDER.unique().tolist())


def measures(frames: dict[str, pd.DataFrame], ages: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Every measure as area by year, from the frames named in ``SOURCE`` and the population by age."""
    men, women = wide(frames["employment"], KØN="M"), wide(frames["employment"], KØN="K")
    paid_men, paid_women = wide(frames["income_sex"], KOEN="M"), wide(frames["income_sex"], KOEN="K")
    people = wide(ages, ALDER="IALT")
    # 1 January of the next year stands for the year before: the figure describes the year that ended.
    immigrants = wide(frames["immigrants"]).rename(columns=lambda y: y - 1)
    cash = wide(frames["cash"])
    return {
        "employment_rate": wide(frames["employment"], KØN="TOT"),
        "gender_employment_gap": (men - women).abs(),
        "gender_income_gap": ((paid_men - paid_women) / paid_men * 100).abs(),
        "women_elected": wide(frames["women"]),
        "cash_benefit_share": cash / adults(ages).reindex(columns=cash.columns) * 1000,
        "negative_wealth": wide(frames["negative_wealth"]),
        "median_wealth": wide(frames["wealth"]) / 1000,
        "children_support": wide(frames["support"]),
        "immigrants": immigrants / people.reindex(columns=immigrants.columns) * 100,
    }


def latest(frames: dict[str, pd.DataFrame], ages: pd.DataFrame) -> dict[str, pd.Series]:
    """The newest year of every measure that has one."""
    return {key: table[max(table.columns)] for key, table in measures(frames, ages).items() if len(table.columns)}


def yearly(frames: dict[str, pd.DataFrame], ages: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Every year of every measure."""
    return measures(frames, ages)
