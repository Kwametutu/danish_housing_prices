"""The SDG and waste pages, and the readme's claims about them, held to the data."""

import re
from pathlib import Path

import pandas as pd

import circular
import i18n
import sdg
import sdg_view
import waste
from test_app import go, load, open_app, text

ROOT = Path(__file__).resolve().parent.parent
GOLD = ROOT / "data" / "gold"
README = (ROOT / "readme.md").read_text(encoding="utf-8")


def test_the_readme_names_the_goals_that_are_scored():
    dim = pd.read_csv(GOLD / "dim_sdg_indicator.csv")
    goals = sorted(set(dim[dim.status == "used"].goal.astype(int)))
    line = re.search(r"Goals scored: ([\d, and]+)\.", README).group(1)
    assert [int(n) for n in re.findall(r"\d+", line)] == goals
    alone = sorted(set(dim[dim.status == "goal not scored"].goal.astype(int)))
    named = re.search(r"Goals ([\d, and]+) each have one measure", README).group(1)
    assert [int(n) for n in re.findall(r"\d+", named)] == alone


def test_the_readme_gives_the_gate_result_that_was_published():
    gate = pd.read_csv(GOLD / "fact_waste_gate.csv")
    kg = gate[gate.measure == "waste_kg"]
    last = kg[(kg.test == "change")].iloc[-1]
    band = kg[kg.test == "band"].iloc[0]
    assert f"{last.within} of {last.municipalities}" in README
    assert f"({last.needed} were needed)" in README
    assert f"{band.within} of {band.municipalities} lay inside" in README
    assert not waste.passed(gate)  # the readme says it fails; if it passes, the readme and page change


def test_the_readme_gives_the_waste_jumps_of_the_last_year():
    raw = {n: (ROOT / "data" / "bronze" / n).read_text(encoding="utf-8") for n in ("laby24.csv", "laby25.csv")}
    towns = pd.read_csv(GOLD / "dim_municipality.csv", dtype=str)
    values = waste.measures(raw)["waste_kg"].values.reindex(towns.area_code[towns.level == "municipality"])
    change = (values[2023] / values[2022] - 1).abs()
    assert "thirteen of 98 municipalities moved more than 25%" in README
    assert int((change > 0.25).sum()) == 13 and round(change.max() * 100) == 204
    assert "by 204%" in README


def test_the_credit_line_and_the_terms_are_in_the_readme():
    assert "Indeholder data, som benyttes i henhold til vilkår for brug af danske offentlige data" in README
    assert "https://miljoeportal.dk/dataansvar/vilkaar-for-brug/" in README
    assert "16 December 2026" in README


def test_the_rules_the_page_states_are_the_ones_the_code_applies():
    rules = " ".join(sdg_view.RULES)
    assert f"{sdg.LOWER_PERCENTILE}%" in rules
    assert "four fifths" in rules and sdg.SHARE == (4, 5)
    assert "three measures" in rules and sdg.MIN_INDICATORS == 3
    assert "five best" in rules and sdg.TOP == 5


def test_the_waste_gate_is_the_one_the_readme_describes():
    assert waste.STABLE == (90, 97) and waste.LIMIT == 0.25 and waste.BAND == (1, 99) and waste.YEARS == 3
    assert "at least 90 of 97 municipalities (91 of 98)" in README and "change by 25% or less" in README


def test_the_sdg_page_shows_the_index_and_what_it_leaves_out():
    app = open_app("sdg")
    shown = " ".join(m.label for m in app.metric)
    assert "SDG index" in shown and "Goals it rests on" in shown
    page = text(app) + " ".join(c.value for c in app.caption)
    assert "What the index leaves out" in page
    assert "does not say that a goal is met" in page


def test_the_sdg_page_for_a_wider_area_says_there_is_no_index():
    app = open_app("sdg")
    app.selectbox(key="area").set_value("000").run()
    assert not app.exception
    assert any("has no index" in i.value for i in app.info)


def test_the_circularity_page_shows_only_the_groups_while_the_gate_fails():
    app = open_app("circular")
    page = text(app)
    assert "Every municipality" not in page
    assert any("did not pass the stability test" in w.value for w in app.warning)
    assert not circular.waste.passed(pd.read_csv(GOLD / "fact_waste_gate.csv"))


def test_the_goal_scores_are_a_radar_with_a_closed_polygon_per_area():
    import streamlit as st
    drawn = []
    real = st.plotly_chart
    st.plotly_chart = lambda figure, **kw: (drawn.append(figure), real(figure, **kw))[1]
    try:
        app = open_app("sdg")
        app.selectbox(key="area").set_value("183").run()  # Ishøj
        app.multiselect(key="vs").set_value(["461"]).run()  # compared with Odense
    finally:
        st.plotly_chart = real
    assert not app.exception
    radar = [f for f in drawn if f.data and f.data[-1].type == "scatterpolar"][-1]
    assert len(radar.data) == 2 and len({t.line.color for t in radar.data}) == 2
    for trace in radar.data:
        assert trace.r[0] == trace.r[-1] and trace.theta[0] == trace.theta[-1], "the polygon is closed"
        assert len(trace.r) == len(sdg_view.scored_goals(load())) + 1
        assert all(0 <= v <= 100 for v in trace.r if v is not None)
    assert "the further out, the higher" in " ".join(c.value for c in app.caption)



def test_no_spoke_label_breaks_a_word_in_either_language():
    """A long Danish word stays whole: "retfærdighed" must not read "ret" / "færdighed"."""
    for language in ("en", "da"):
        with i18n.using(language):
            for goal, short in sdg_view.SHORT.items():
                words = i18n.t(short).split()
                lines = sdg_view.spoke(goal).split("<br>")[1:]
                assert [w for line in lines for w in line.split()] == words, (language, goal, lines)


def test_the_bottom_spoke_labels_have_room_below_the_circle():
    """A label of three lines (15 px each and a gap) must fit under the polar area, as drawn at laptop width."""
    import streamlit as st
    drawn = []
    real = st.plotly_chart
    st.plotly_chart = lambda figure, **kw: (drawn.append(figure), real(figure, **kw))[1]
    try:
        app = open_app("sdg")
        app.selectbox(key="area").set_value("183").run()
    finally:
        st.plotly_chart = real
    radar = [f for f in drawn if f.data and f.data[-1].type == "scatterpolar"][-1]
    layout = radar.layout
    plot_height = layout.height - layout.margin.t - layout.margin.b
    room = layout.margin.b + layout.polar.domain.y[0] * plot_height
    longest = 0
    for language in ("en", "da"):
        with i18n.using(language):
            longest = max(longest, *(sdg_view.spoke(g).count("<br>") + 1 for g in sdg_view.scored_goals(load())))
    assert room >= 15 * longest + 5, f"{room:.0f} px under the circle for a {longest}-line label"
    # The rule: chart text is 12 px or more, the scale of the radius too.
    assert layout.polar.radialaxis.tickfont.size >= 12 and layout.polar.angularaxis.tickfont.size >= 12
