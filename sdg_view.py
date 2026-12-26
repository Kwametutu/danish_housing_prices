"""The SDG page: a partial index of the UN Sustainable Development Goals for each municipality.

``sdg.py`` makes the scores; this page shows them with what they leave out. The index compares
municipalities with each other: it does not say that a goal is met anywhere.
"""

import html

import pandas as pd
import streamlit as st

import area_profile
import context
import device
import i18n
import radar
import regions
import sdg
import sdg_progress
import theme
from i18n import mark, t

SOURCES = mark(
    "Method: SDSN and Bertelsmann Stiftung, Sustainable Development Report 2025 (printed pages 50-52) and "
    "United States Sustainable Development Report 2021 (printed pages 61-63); progress arrows: Sustainable "
    "Development Report 2024 (annex, printed pages 74-75). Air-quality bounds: WHO "
    "global air quality guidelines 2021, the table of annual guideline levels (printed page xvii). Figures: Statistics Denmark, "
    "Danmarks Miljøportal, Aarhus University (DCE), Energinet and the other sources of the measures.")
RULES = (
    mark("Each measure is rescaled to a score from 0 (the worst 2.5% of municipalities) to 100 (the best "
         "level), and a municipality beyond either end scores 0 or 100."),
    mark("The best level is a science-based limit where one is set (the WHO's yearly guideline for fine "
         "particles) and otherwise the average of the five best municipalities, as for nitrogen dioxide, "
         "where every municipality is already below the WHO guideline."),
    mark("A goal's score is the plain average of its measures, and the index is the plain average of the "
         "goals, so every goal weighs the same. Nothing is estimated for a missing figure."),
    mark("A measure is used only if at least four fifths of the municipalities have a figure. "
         "A goal is scored only if three measures remain (our rule, not the UN's). A municipality is "
         "scored on a goal with the measures it has, from three up (a measure withheld for a small island "
         "does not remove the goal), and needs four fifths of the scored goals to get an index."),
)
ARROWS = {
    "on_track": mark("On track"), "improving": mark("Moderately improving"),
    "stagnating": mark("Stagnating"), "decreasing": mark("Decreasing"),
}
PROGRESS = (
    mark("For each measure we compare its score in the first year of its history with the score in the last "
         "year, on the scale of the index. The gain needed to reach 100 by 2030 is the required rate; the gain "
         "made so far, per year, is the observed rate."),
    mark("On track: the observed rate is at least the required one, or the score is already 100. Moderately "
         "improving: at least half of the required rate. Stagnating: less than half, or no gain. Decreasing: "
         "the score decreased."),
    mark("A goal's arrow is the average of the arrows of its measures that have a yearly history, rounded up "
         "at the half, and is shown only when at least two of them do."),
    mark("This follows the Sustainable Development Report 2024 (annex, printed pages 74-75) with three "
         "differences: the history starts in 2016, or in 2018 for measures averaged over three years, not "
         "in 2015; the best level is the one used for the index, not the report's green threshold; and "
         "every year is scored on today's scale, so a change in score is a change in the figure."),
)
PROGRESS_LIMIT = mark(
    "The arrow rests on the first and the last year only, so one unusual year moves it. Counting every year "
    "instead changes about one arrow in five, mostly by one step. Measures with no yearly history, such as "
    "nature and air quality, have no arrow, and a goal whose measures have none has none.")
LIMITS = mark(
    "Several measures describe inputs, such as class size, rather than results. A few overlap: forest is "
    "part of nature, and burglary is part of all offences. Wind and solar power count the capacity that "
    "stands in the municipality, not what its residents use. The goals are scored on different "
    "numbers of measures, and a score of 100 means only that a municipality is as good as the five best, "
    "not that the goal is met.")


def plain_table(frame: pd.DataFrame, decimals: dict[str, int | None] | None = None, markup: bool = False) -> None:
    """A table that wraps to the screen, so that a phone never scrolls it sideways.

    Numbers are right-aligned and written with the reader's separators; a missing one is a dash.
    A column given ``None`` holds text that is already written, and is right-aligned too. With ``markup``
    a cell may hold the markup of ``arrow_text``.
    """
    decimals = decimals or {}

    def cell(column, value):
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return "—"
        if decimals.get(column) is not None:
            return i18n.number(float(value), decimals[column])
        return str(value).replace("|", "/")

    head = "| " + " | ".join(frame.columns) + " |"
    align = "|" + "|".join("---:" if c in decimals else ":---" for c in frame.columns) + "|"
    body = ["| " + " | ".join(cell(c, v) for c, v in zip(frame.columns, row)) + " |"
            for row in frame.itertuples(index=False)]
    st.markdown("\n".join([head, align, *body]), unsafe_allow_html=markup)


def scored_goals(data) -> list[int]:
    used = data.sdg_dim[data.sdg_dim.status == "used"]
    return sorted(set(used.goal.astype(int)))


def goal_name(goal: int) -> str:
    return f"{goal}. {t(sdg.GOALS[goal])}"


def of_area(data, code: str) -> pd.DataFrame:
    return data.sdg_scores[data.sdg_scores.area_code == code]


def typical(data, level: str, key: str) -> float | None:
    part = data.sdg_scores[(data.sdg_scores.level == level) & (data.sdg_scores.key == key)
                           & data.sdg_scores.area_code.isin(data.towns)].score
    return None if part.empty else float(part.median())


def score_of(data, code: str, level: str, key: str) -> float | None:
    if code == area_profile.MEDIAN:
        return typical(data, level, key)
    part = data.sdg_scores[(data.sdg_scores.area_code == code) & (data.sdg_scores.level == level)
                           & (data.sdg_scores.key == key)].score
    return None if part.empty else float(part.iloc[0])


def points(value: float | None) -> str:
    return "—" if value is None else i18n.number(value, 0)


def of_100(value: float | None) -> str:
    """A score as every card writes it: never a bare number."""
    return "—" if value is None else t("{score} of 100", score=points(value))


BAND = 2.0  # index points: municipalities this close to each other are not told apart


def rank_band(scores: pd.Series, mine: float, band: float = BAND) -> tuple[int, int]:
    """The best and the worst rank a municipality could hold if every score within ``band`` points tied.

    ``scores`` are the indexes of all municipalities, ``mine`` the one in question (it is among them).
    """
    return int((scores > mine + band).sum()) + 1, int((scores >= mine - band).sum())


def near_middle(scores: pd.Series, band: float = BAND) -> int:
    """How many municipalities lie within ``band`` points of the middle one."""
    middle = float(scores.median())
    return int(((scores - middle).abs() <= band).sum())


def withheld(data) -> tuple[list[str], str | None]:
    """The municipalities that lack a measure of a scored goal that the others have, and the measure."""
    used = data.sdg_dim[data.sdg_dim.status == "used"]
    rows = data.sdg_scores[(data.sdg_scores.level == "indicator") & data.sdg_scores.area_code.isin(data.towns)]
    have = rows.groupby("key").area_code.apply(set)
    full = max(len(a) for a in have) if len(have) else 0
    short = [k for k in used.key if k in have.index and len(have[k]) < full]
    if not short:
        return [], None
    key = min(short, key=lambda k: len(have[k]))
    missing = sorted(set(data.towns) - have[key])
    return [data.names[c] for c in missing], key


def limits_note(data) -> str:
    """The plain limits of the index, with every number read from the scores."""
    used = data.sdg_dim[data.sdg_dim.status == "used"]
    goals = scored_goals(data)
    per_goal = used.groupby("goal").key.count()
    index = data.sdg_scores[(data.sdg_scores.level == "index") & data.sdg_scores.area_code.isin(data.towns)].score
    text = t("This index covers {goals} of the {possible} goals, with {low} to {high} measures each. The other "
             "{rest} goals have too few measures that exist for every municipality and are not scored. It "
             "compares municipalities with each other: a score of 100 means as good as the average of the five "
             "best municipalities, not that a goal is met. Every goal weighs the same, and a goal needs at "
             "least {minimum} measures (our rule, not the UN's).",
             goals=len(goals), possible=len(sdg.GOALS), low=int(per_goal.min()), high=int(per_goal.max()),
             rest=len(sdg.GOALS) - len(goals), minimum=sdg.MIN_INDICATORS)
    text += " " + t("{near} municipalities lie within {points} index points of the middle municipality, so "
                    "differences of a few places are not meaningful, and the page shows a band of ranks, not "
                    "one rank. The Sustainable Development Report gives the same warning for gaps of two or "
                    "three places.", near=near_middle(index), points=i18n.number(BAND, 0))
    text += " " + t("Several measures are counted per resident or per area and favour municipalities with few "
                    "residents or much open land (solar and wind capacity per resident, green land per "
                    "resident), and offences include those involving visitors. Goal 7 leaves out district "
                    "heating. Wind and solar capacity is counted where it stands, not where it is used.")
    names, key = withheld(data)
    if names:
        label = t(context.BY_KEY[key].label).lower()
        goal = int(used.set_index("key").goal[key])
        scores = data.sdg_scores
        first = {n: c for c, n in data.names.items()}[names[0]]
        health = int(((scores.area_code == first) & (scores.level == "indicator") & (scores.goal == goal)).sum())
        words = (mark("{names} has no published figure for {measure}, so that goal rests on {count} measures "
                      "there.") if len(names) == 1 else
                 mark("{names} have no published figure for {measure}, so that goal rests on {count} measures "
                      "for them."))
        text += " " + t(words, names=", ".join(names[:-1]) + (" " + t("and") + " " if len(names) > 1 else "") + names[-1],
                        measure=label, count=health)
    return text


def cards(data, pick) -> None:
    name = data.names[pick.area]
    index = data.sdg_scores[data.sdg_scores.level == "index"].set_index("area_code")
    if pick.area not in index.index:
        st.info(t("{name} has no index: it is calculated for municipalities with enough figures. "
                  "Pick a municipality under Area.", name=name))
        return
    mine = index.loc[pick.area]
    low, high = rank_band(index.loc[index.index.isin(data.towns)].score, float(mine.score))
    goals = of_area(data, pick.area)
    goals = goals[goals.level == "goal"].set_index("key").score
    best, worst = goals.idxmax(), goals.idxmin()
    with st.container(key="cards_sdg"):
        st.metric(t("SDG index"), of_100(mine.score),
                  t("Place {low} to {high} of {count}", low=low, high=high, count=int(index.index.isin(data.towns).sum())),
                  delta_color="off", delta_arrow="off", border=True,
                  help=t("The average of the goal scores. It rests on the goals shown here, not on all {possible}.",
                         possible=len(sdg.GOALS)) + " " + t(
                      "Typical municipality: {typical}. Scores within {points} points are counted as equal, so the "
                      "place is a band.", typical=of_100(typical(data, "index", "index")), points=i18n.number(BAND, 0)))
        st.metric(t("Goals it rests on"), t("{goals} of {possible}", goals=int(mine.goals), possible=len(scored_goals(data))),
                  t("{indicators} measures", indicators=int(mine.indicators)), delta_color="off",
                  delta_arrow="off", border=True,
                  help=t("A municipality with a missing figure may have a goal left out of its index."))
        st.metric(t("Highest goal"), of_100(goals[best]),
                  goal_name(int(best)), delta_color="off", delta_arrow="off", border=True)
        st.metric(t("Lowest goal"), of_100(goals[worst]),
                  goal_name(int(worst)), delta_color="off", delta_arrow="off", border=True)


ICON_CREDIT = mark(
    "Goal icons: the United Nations Sustainable Development Goals; the Danish versions from verdensmaal.org "
    "([CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/)). The United Nations has not endorsed this page.")


def goal_chart(data, pick) -> None:
    """One polygon per area on a 0-100 scale: the shape shows where an area is strong and weak.

    A radar suits this because the scored goals share one scale and the shape is the point; the
    goals have no natural order, so the figures are also given in the table under the chart.
    Each spoke ends in the goal's own icon, which carries its number and name (``radar.py``).
    """
    goals = scored_goals(data)
    lines = area_profile.compared_lines(data, pick, national=False)
    series = [radar.Series(name, shade, dash, [score_of(data, code, "goal", str(g)) for g in goals])
              for code, name, shade, dash in lines]
    spokes = [radar.Spoke(g, goal_name(g), "\n".join(
        [goal_name(g), *(f"{one.name}: {points(one.values[k])}" for one in series)]))
        for k, g in enumerate(goals)]
    # Markdown, not st.html: the latter strips drawings.
    st.markdown(radar.markup(
        spokes, series, language=i18n.lang(), size=radar.PHONE if device.phone() else radar.DESKTOP,
        label=t("Radar of the score for each goal"), paper=theme.colours()["line"],
        value_text=lambda spoke, one, value: t("{goal}: {value} of 100 ({name})", goal=spoke.name,
                                               value=points(value), name=one.name)), unsafe_allow_html=True)
    mark("Goal")  # the first heading, translated under the chart
    frame = pd.DataFrame({"Goal": [goal_name(g) for g in goals],
                          **{one.name: [points(v) for v in one.values] for one in series}})
    theme.chart_table(frame)
    st.caption(t("Score from 0 to 100 for each goal; the further out, the higher. A gap in the shape means the "
                 "municipality has too few figures for that goal.") + " " + t(ICON_CREDIT))


def coverage(data) -> pd.DataFrame:
    """Every one of the seventeen goals: how many measures exist for all municipalities, and whether it is scored."""
    rows = []
    for goal in sdg.GOALS:
        part = data.sdg_dim[(data.sdg_dim.goal == goal) & data.sdg_dim.status.isin(["used", "goal not scored"])]
        scored = bool((part.status == "used").any())
        rows.append({
            t("Goal"): goal_name(goal),
            t("Measures"): len(part),
            t("In the index"): t("Yes") if scored else t("No"),
            t("Measured by"): ", ".join(t(context.BY_KEY[k].label) for k in part.key) if len(part) else "—",
        })
    return pd.DataFrame(rows)


def left_out(data) -> None:
    table = coverage(data)
    plain_table(table.drop(columns=t("Measured by")), {t("Measures"): 0})
    with st.expander(t("Measures under each goal")):
        st.markdown("\n".join(f"- **{row[t('Goal')]}**: {row[t('Measured by')]}" for _, row in table.iterrows()))
    st.caption(t("A goal is in the index only with at least three measures that exist for every municipality. "
                 "The index therefore says nothing about the goals marked No."))


# The four arrows of the SDG Dashboards: a disc in the report's traffic-light colours with an arrow that
# turns from up (on track) through up-right and right to down. The word always stands beside it, so
# colour is never the only signal.
DISC = {"on_track": ("#2e7d32", "#ffffff", -90), "improving": ("#f2b705", "#1f1f1f", -45),
        "stagnating": ("#e8730c", "#ffffff", 0), "decreasing": ("#c62828", "#ffffff", 90)}


def arrow_svg(arrow: str) -> str:
    fill, ink, angle = DISC[arrow]
    return (f'<svg role="img" aria-label="{html.escape(t(ARROWS[arrow]))}" width="20" height="20" '
            f'viewBox="0 0 20 20" style="vertical-align:-5px;margin-right:6px">'
            f'<circle cx="10" cy="10" r="10" fill="{fill}"/>'
            f'<g transform="rotate({angle} 10 10)" fill="none" stroke="{ink}" stroke-width="2.2" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 10h11M11 5.5l4.5 4.5-4.5 4.5"/></g></svg>')


def arrow_text(arrow: str) -> str:
    return f"{arrow_svg(arrow)}{html.escape(t(ARROWS[arrow]))}"


def progress_of(data, code: str, level: str) -> pd.DataFrame:
    table = data.sdg_progress
    return table[(table.area_code == code) & (table.level == level)].set_index("key")


def progress(data, pick) -> None:
    """One arrow for each goal that has enough measures with a yearly history."""
    mine = progress_of(data, pick.area, "goal")
    rows = []
    for goal in scored_goals(data):
        have = mine.loc[str(goal)] if str(goal) in mine.index else None
        rows.append({
            t("Goal"): goal_name(goal),
            t("Progress"): arrow_text(have.arrow) if have is not None else None,
            t("Based on"): t("{measures} of {all} measures", measures=int(have.measures), all=int(have.of))
            if have is not None else None,
        })
    if mine.empty:
        st.caption(t("Progress is calculated for each municipality. Pick one under Area."))
        return
    plain_table(pd.DataFrame(rows), {t("Progress"): None, t("Based on"): None}, markup=True)
    st.caption(t("Arrows compare the gain so far with the gain needed to reach the best level by 2030. "
                 "A dash: fewer than two measures of the goal have a yearly history."))


@st.fragment
def behind(data, pick) -> None:
    """The measures behind one goal for the chosen municipality; picking reruns only this panel."""
    goals = scored_goals(data)
    goal = i18n.choose(st.pills, t("Goal"), goals, names=lambda g: f"{g}. {sdg.GOALS[g]}", shown=goal_name,
                       default=goals[0], required=True, key="sdg_goal", persist_state="session")
    mine = of_area(data, pick.area)
    mine = mine[(mine.level == "indicator") & (mine.goal == goal)].set_index("key")
    rows = []
    for _, row in data.sdg_dim[(data.sdg_dim.goal == goal) & (data.sdg_dim.status == "used")].iterrows():
        i = context.BY_KEY[row.key]
        have = row.key in mine.index
        rows.append({
            t("Measure"): f"{t(i.label)}, {t(i.unit)}",
            t("Value"): area_profile.text(float(mine.value[row.key]), i.decimals) if have else None,
            t("Score, out of 100"): float(mine.score[row.key]) if have else None,
            t("Best"): t("Higher") if row.better == "higher" else t("Lower"),
        })
    frame = pd.DataFrame(rows)
    if frame.empty or pick.area not in set(data.sdg_scores.area_code):
        st.caption(t("No figures for this area."))
        return
    moves = progress_of(data, pick.area, "indicator")
    frame[t("Progress")] = [
        f"{arrow_text(moves.arrow[k])} ({int(moves.start_year[k])}-{int(moves.end_year[k])})" if k in moves.index else None
        for k in data.sdg_dim[(data.sdg_dim.goal == goal) & (data.sdg_dim.status == "used")].key]
    plain_table(frame, {t("Value"): None, t("Score, out of 100"): 0, t("Progress"): None}, markup=True)
    st.caption(t("Score 100: as good as the best level; 0: as poor as the worst 2.5% of municipalities. A "
                 "dash: no figure is published."))


def ranked(data, pick) -> None:
    index = data.sdg_scores[(data.sdg_scores.level == "index") & data.sdg_scores.area_code.isin(data.towns)]
    index = index.sort_values("score", ascending=False)
    order = list(index.area_code)
    scores = index.set_index("area_code").score
    bands = [rank_band(scores, float(scores[c])) for c in order]
    table = pd.DataFrame({
        t("Possible places"): [f"{a}-{b}" for a, b in bands],
        t("Municipality"): [data.names[c] for c in order],
        t("Index, out of 100"): index.score.round(0).to_numpy(),
        t("Goals"): index.goals.astype(int).to_numpy(),
    })
    shown = regions.rows(data, order, pick.area)
    theme.table(table.iloc[shown].reset_index(drop=True), {t("Index, out of 100"): "%.0f", t("Goals"): "%d"},
                bars={t("Index, out of 100"): (0, 100)}, shade=regions.shade(order, shown, pick.area),
                height=regions.height(shown))


def bounds(data) -> None:
    """Each measure's bounds and the rule that set them, so a reader can check the scale."""
    used = data.sdg_dim[data.sdg_dim.status == "used"]
    rows = []
    for _, row in used.iterrows():
        i = context.BY_KEY[row.key]
        science = t("WHO limit") if row.upper_rule == 3 else ""
        rows.append({t("Measure"): f"{t(i.label)}, {t(i.unit)}" + (f" ({science})" if science else ""),
                     t("Scores 100"): area_profile.text(row.upper_bound, i.decimals + 1),
                     t("Scores 0"): area_profile.text(row.lower_bound, i.decimals + 1)})
    plain_table(pd.DataFrame(rows), {t("Scores 100"): None, t("Scores 0"): None})


def draw(data, pick) -> None:
    name = data.names[pick.area]
    st.markdown("#### " + t("Sustainable Development Goals in {name}", name=name))
    st.caption(t("A partial index of the UN goals, for the goals that can be measured with figures that exist "
                 "for every municipality. It compares municipalities with each other and does not say that "
                 "a goal is met."))
    cards(data, pick)
    st.caption(limits_note(data))
    theme.section(t("Score for each goal, out of 100"), "nature", "flag")
    if pick.area in set(data.sdg_scores.area_code):
        goal_chart(data, pick)
    else:
        st.caption(t("The scores are calculated for each municipality. Pick one under Area."))
    theme.section(t("Progress towards 2030"), "nature", "trending_up")
    progress(data, pick)
    theme.section(t("What the index leaves out"), "nature", "rule")
    left_out(data)
    theme.section(t("Behind the score"), "nature", "list_alt")
    behind(data, pick)
    with st.expander(t("All {count} municipalities, highest index first", count=len(data.towns))):
        ranked(data, pick)
    with st.expander(t("How the index is made")):
        st.markdown("\n".join(f"- {t(rule)}" for rule in RULES))
        st.markdown(t(LIMITS))
        st.markdown("\n".join(f"- {t(rule)}" for rule in PROGRESS))
        st.markdown(t(PROGRESS_LIMIT))
        bounds(data)
        st.caption(t(SOURCES))
