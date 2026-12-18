"""The SDG page: a partial index of the UN Sustainable Development Goals for each municipality.

``sdg.py`` makes the scores; this page shows them with what they leave out. The index compares
municipalities with each other: it does not say that a goal is met anywhere.
"""

import html
import textwrap

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import area_profile
import context
import i18n
import nature
import sdg
import sdg_progress
import theme
from i18n import mark, t

SOURCES = mark(
    "Method: SDSN and Bertelsmann Stiftung, Sustainable Development Report 2025 (printed pages 50-52) and "
    "United States Sustainable Development Report 2021 (printed pages 61-63). Air-quality bounds: WHO "
    "global air quality guidelines 2021, the table of annual guideline levels (printed page xvii). Figures: Statistics Denmark, "
    "Danmarks Miljøportal, Aarhus University (DCE), Energinet and the other sources of the measures.")
RULES = (
    mark("Each measure is rescaled to 0 (the worst 2.5% of municipalities) to 100 (the best level), and a "
         "municipality beyond either end scores 0 or 100."),
    mark("The best level is a science-based limit where one is set (the WHO's yearly guideline for fine "
         "particles and nitrogen dioxide) and otherwise the average of the five best municipalities."),
    mark("A goal's score is the plain average of its measures, and the index is the plain average of the "
         "goals, so every goal weighs the same. Nothing is estimated for a missing figure."),
    mark("A measure is used only if at least four fifths of the municipalities have a figure. "
         "A goal is scored only if three measures remain (our rule, not the UN's). A municipality needs "
         "four fifths of a goal's measures to get a score for that goal, and four fifths of the scored "
         "goals to get an index."),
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
         "the score fell."),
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


def cards(data, pick) -> None:
    name = data.names[pick.area]
    index = data.sdg_scores[data.sdg_scores.level == "index"].set_index("area_code")
    if pick.area not in index.index:
        st.info(t("{name} has no index: it is calculated for municipalities with enough figures. "
                  "Pick a municipality under Area.", name=name))
        return
    mine = index.loc[pick.area]
    rank = int((index.loc[index.index.isin(data.towns)].score > mine.score).sum()) + 1
    goals = of_area(data, pick.area)
    goals = goals[goals.level == "goal"].set_index("key").score
    best, worst = goals.idxmax(), goals.idxmin()
    with st.container(key="cards_sdg"):
        st.metric(t("SDG index"), points(mine.score) + i18n.percent_gap() + t("of 100"),
                  t("Typical municipality: {typical}. Number {rank} of {count}", typical=points(typical(data, "index", "index")),
                    rank=rank, count=int(index.index.isin(data.towns).sum())),
                  delta_color="off", delta_arrow="off", border=True,
                  help=t("The average of the goal scores. It rests on the goals shown here, not on all 17."))
        st.metric(t("Goals it rests on"), t("{goals} of {possible}", goals=int(mine.goals), possible=len(scored_goals(data))),
                  t("{indicators} measures", indicators=int(mine.indicators)), delta_color="off",
                  delta_arrow="off", border=True,
                  help=t("A municipality with a missing figure may have a goal left out of its index."))
        st.metric(t("Highest goal"), points(goals[best]),
                  goal_name(int(best)), delta_color="off", delta_arrow="off", border=True)
        st.metric(t("Lowest goal"), points(goals[worst]),
                  goal_name(int(worst)), delta_color="off", delta_arrow="off", border=True)


# What each spoke of the radar says, short enough to stand beside the chart on a phone.
SHORT = {
    1: mark("No poverty"), 2: mark("Zero hunger"), 3: mark("Health"), 4: mark("Education"),
    5: mark("Gender equality"), 6: mark("Clean water"), 7: mark("Clean energy"), 8: mark("Work and growth"),
    9: mark("Industry"), 10: mark("Equality"), 11: mark("Cities"), 12: mark("Consumption"),
    13: mark("Climate"), 14: mark("Life below water"), 15: mark("Life on land"), 16: mark("Peace and justice"),
    17: mark("Partnerships"),
}
FILL = 0.16  # how much of the polygon's colour shows inside it


def spoke(goal: int) -> str:
    """A spoke's label: the number, then the short name on as many short lines as it needs.

    Lines of at most 11 characters keep a label inside the margin beside the polygon on a phone;
    a word longer than that stays whole, because a split word ("ret" / "færdighed") reads wrongly.
    """
    return f"<b>{goal}</b><br>" + "<br>".join(textwrap.wrap(t(SHORT[goal]), 11, break_long_words=False))


def translucent(colour: str, alpha: float) -> str:
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({red},{green},{blue},{alpha})"


def goal_chart(data, pick) -> None:
    """One polygon per area on a 0-100 scale: the shape shows where an area is strong and weak.

    A radar suits this because the seven goals share one scale and the shape is the point; the
    goals have no natural order, so the figures are also given in the table under the chart.
    """
    goals = scored_goals(data)
    lines = [line for line in area_profile.compared_lines(data, pick, national=False)]
    symbols = ("circle", "square", "diamond", "triangle-up", "cross")
    figure = go.Figure()
    for place, (code, name, shade, dash) in enumerate(lines):
        values = [score_of(data, code, "goal", str(g)) for g in goals]
        ring = [*goals, goals[0]]  # a polygon is closed by returning to its first spoke
        figure.add_trace(go.Scatterpolar(
            r=[*values, values[0]], theta=[spoke(g) for g in ring], customdata=[goal_name(g) for g in ring],
            name=name, mode="lines+markers", fill="toself", fillcolor=translucent(shade, FILL),
            line={"color": shade, "width": 2.8, "dash": dash},
            marker={"color": shade, "size": 8, "symbol": symbols[place % len(symbols)]},
            hovertemplate=t("%{{customdata}}: %{{r:.0f}} of 100<extra>{name}</extra>", name=name)))
    grid = "rgba(128,128,128,0.35)"
    theme.plot(
        figure, 420 if nature.map_width() < 400 else 560, showlegend=True,
        # The bottom row of labels (up to three lines, 15 px each) hangs below the circle.
        margin={"l": 12, "r": 12, "t": 72, "b": 56},
        polar={"bgcolor": "rgba(0,0,0,0)", "domain": {"x": [0.2, 0.8], "y": [0.0, 0.86]},
               "radialaxis": {"range": [0, 100], "tickvals": [25, 50, 75, 100], "angle": 90, "tickangle": 0,
                              "gridcolor": grid, "linecolor": grid, "tickfont": {"size": 12}, "ticks": ""},
               "angularaxis": {"direction": "clockwise", "rotation": 90, "gridcolor": grid, "linecolor": grid,
                               "tickfont": {"size": 12}}})
    st.caption(t("Score from 0 to 100 for each goal; the further out, the higher. A gap in a polygon means "
                 "the municipality has too few figures for that goal."))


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
            t("Score"): float(mine.score[row.key]) if have else None,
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
    plain_table(frame, {t("Value"): None, t("Score"): 0, t("Progress"): None}, markup=True)
    st.caption(t("Score 100: as good as the best level; 0: as low as the worst 2.5% of municipalities. A dash: "
                 "no figure is published."))


def ranked(data, pick) -> None:
    index = data.sdg_scores[(data.sdg_scores.level == "index") & data.sdg_scores.area_code.isin(data.towns)]
    index = index.sort_values("score", ascending=False)
    order = list(index.area_code)
    table = pd.DataFrame({
        t("Rank"): range(1, len(order) + 1),
        t("Municipality"): [data.names[c] for c in order],
        t("Index"): index.score.round(0).to_numpy(),
        t("Goals"): index.goals.astype(int).to_numpy(),
    })
    theme.table(table, {t("Index"): "%.0f", t("Goals"): "%d"}, bars={t("Index"): (0, 100)},
                shade={order.index(pick.area): "area"} if pick.area in order else None, height=38 + 35 * 11)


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
    theme.section(t("Score for each goal"), "nature", "flag")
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
