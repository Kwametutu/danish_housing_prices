"""Household waste and its treatment: an experimental look at circularity.

Statistics Denmark's household-waste figures are compiled by municipality, but a single municipality's
figure is more uncertain than the national totals (the table's footnote), so the page shows municipalities
only if the figures pass the stability test in ``waste.gate``. Otherwise it shows the five municipality
groups. There is no single circularity score.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import i18n
import regions
import theme
import waste
from i18n import mark, t

LIMITS = mark(
    "This is experimental. It covers household waste only: it has no figures on secondary materials, trade "
    "in recyclables or the footprint of what is consumed, which the EU's circular-economy indicators "
    "also use. All four measures rest on one source, Statistics Denmark's household-waste tables. "
    "Statistics Denmark's table notes that data on waste by municipality are more uncertain than the "
    "national totals, so figures for a single municipality are guidance.")
TESTS = {"change": mark("Change from one three-year period to the next"),
         "band": mark("Within the range of the five groups")}


def pooled(fact: pd.DataFrame, measure: str, years: list[int], codes: list[str]) -> pd.Series:
    """One figure per area for the pooled years (the plain mean of the years' figures)."""
    part = fact[(fact.measure == measure) & fact.year.isin(years) & fact.area_code.isin(codes)]
    wide = part.pivot(index="area_code", columns="year", values="value").reindex(codes)
    return wide.mean(axis=1, skipna=False)


def latest_years(fact: pd.DataFrame) -> list[int]:
    return waste.pooled_periods(sorted(fact.year.unique()))[-1]


def pooled_years(fact: pd.DataFrame, period: str) -> list[int]:
    """The three years a figure averages: the latest, or those ending in the chosen year."""
    if period == "latest":
        return latest_years(fact)
    return list(range(int(period) - waste.YEARS + 1, int(period) + 1))


def result(data) -> None:
    """What the stability test found, in numbers."""
    gate = data.waste_gate
    table = pd.DataFrame({
        t("Measure"): [t(waste.MEASURES[m][0]) for m in gate.measure],
        t("Test"): [t(TESTS[k]) for k in gate.test],
        t("Periods"): [a if k == "band" else f"{a} → {b}" for a, b, k in zip(gate["from"], gate["to"], gate.test)],
        t("Municipalities that pass"): [f"{w} / {n}" for w, n in zip(gate.within, gate.municipalities)],
        t("Needed"): gate.needed.astype(int).to_numpy(),
        t("Passed"): [t("Yes") if p else t("No") for p in gate.passed],
    })
    theme.table(table, height=38 + 35 * (len(table) + 1))
    st.caption(t("The test: after pooling three years, at least {need} of the {count} municipalities "
                 "must change by {limit}% or less from one period to the next on "
                 "every measure, and every figure for waste per resident must lie between the {low}st and "
                 "{high}th percentile of the five group values.", need=waste.needed(len(data.towns)),
                 count=len(data.towns), limit=int(waste.LIMIT * 100), low=waste.BAND[0], high=waste.BAND[1]))


def groups_chart(data, period: str) -> None:
    """The five groups on the chosen measure, for three years pooled, beside Denmark."""
    measure = i18n.choose(st.pills, t("Measure"), list(waste.MEASURES), names=lambda k: waste.MEASURES[k][0],
                          default="waste_kg", required=True, key="waste_measure", persist_state="session")
    name, unit = waste.MEASURES[measure]
    years = pooled_years(data.waste, period)
    codes = [*waste.GROUPS, waste.COUNTRY]
    values = pooled(data.waste, measure, years, codes)
    colour = theme.colours()
    figure = go.Figure(go.Bar(
        y=[t(waste.GROUP_NAMES[c]) if c in waste.GROUP_NAMES else data.names[c] for c in codes], x=values.to_numpy(),
        orientation="h", marker={"color": [colour["violet"]] * len(waste.GROUPS) + [colour["grey"]],
                                 "cornerradius": 3},
        hovertemplate=t("%{{y}}: %{{x:,.0f}} {unit}<extra></extra>", unit=t(unit))))
    theme.plot(figure, 300, xaxis={"rangemode": "tozero", "ticksuffix": "%" if unit.startswith("%") else ""},
               yaxis={"autorange": "reversed", "automargin": True})
    st.caption(t("{name}, {unit}, the average of {first} to {last}. Source: Statistics Denmark, tables LABY24 and "
                 "LABY25.", name=t(name), unit=t(unit), first=years[0], last=years[-1]))
    with st.expander(t("Show every year as a table")):
        wide = data.waste[(data.waste.measure == measure) & data.waste.area_code.isin(codes)].pivot(
            index="area_code", columns="year", values="value").reindex(codes)
        wide.index = [t(waste.GROUP_NAMES[c]) if c in waste.GROUP_NAMES else data.names[c] for c in codes]
        table = wide.rename_axis(t("Group")).reset_index()
        table.columns = [str(c) for c in table.columns]
        theme.table(table, {str(c): "%.1f" for c in wide.columns}, height=38 + 35 * (len(table) + 1))


def municipalities(data, period: str, area: str) -> None:
    """Shown only when the gate passes: every municipality on each measure, three years pooled."""
    years = pooled_years(data.waste, period)
    frame = pd.DataFrame({t(waste.MEASURES[m][0]) + ", " + t(waste.MEASURES[m][1]): pooled(data.waste, m, years, data.towns)
                          for m in waste.MEASURES})
    frame.insert(0, t("Municipality"), [data.names[c] for c in frame.index])
    order = list(frame.index)
    shown = regions.rows(data, order, area)
    theme.table(frame.iloc[shown].reset_index(drop=True), {c: "%.1f" for c in frame.columns[1:]},
                shade=regions.shade(order, shown, area), height=regions.height(shown))


def draw(data, pick) -> None:
    st.markdown("#### " + t("Waste and recycling (experimental)"))
    st.caption(t("Circularity means keeping materials in use. Only household waste can be measured for every "
                 "municipality, so this page shows how much each group of municipalities produces and how "
                 "it is treated."))
    ok = waste.passed(data.waste_gate)
    theme.section(t("Can single municipalities be shown?"), "nature", "fact_check")
    (st.success if ok else st.warning)(
        t("The figures for single municipalities passed the stability test, so they are shown, as guidance."
          if ok else
          "The figures for single municipalities did not pass the stability test, so only the five groups "
          "of municipalities are shown. A single municipality's figure can jump from one year to the next."))
    result(data)
    theme.section(t("Waste by group of municipalities"), "nature", "recycling")
    groups_chart(data, pick.period)
    if ok:
        theme.section(t("Every municipality"), "nature", "list")
        municipalities(data, pick.period, pick.area)
    st.caption(t(LIMITS))
