"""The SDG and waste pages, and the readme's claims about them, held to the data."""

import math
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

import circular
import radar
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


def test_the_goal_scores_are_a_radar_with_every_icon_an_area_each_and_the_figures_in_a_table():
    app = open_app("sdg")
    drawn = []
    now = sys.modules["radar"]  # the app reloads its modules when a test runs it, so take the one now loaded
    real = now.markup

    def keep(spokes, series, **kw):
        drawn.append((spokes, series, kw, real(spokes, series, **kw)))
        return drawn[-1][3]

    now.markup = keep
    try:
        app.selectbox(key="area").set_value("183").run()  # Ishøj
        app.multiselect(key="vs").set_value(["461"]).run()  # compared with Odense
    finally:
        now.markup = real
    assert not app.exception
    spokes, series, kw, html = drawn[-1]
    assert [s.goal for s in spokes] == sdg_view.scored_goals(load())
    assert len(series) == 2 and len({one.colour for one in series}) == 2
    assert all(len(one.values) == len(spokes) for one in series)
    assert all(0 <= v <= 100 for one in series for v in one.values if v is not None)
    assert html.count("<image ") == len(spokes) and "Ishøj" in html and "Odense" in html
    assert any("Show as a table" in e.label for e in app.expander)
    assert any("Chart of Ishøj, Odense" in m.value and "sr-only" in m.value for m in app.markdown)
    captions = " ".join(c.value for c in app.caption)
    assert "the further out, the higher" in captions and "has not endorsed" in captions


def test_every_goal_has_its_official_icon_in_both_languages():
    for language in ("en", "da"):
        for goal in sdg_view.scored_goals(load()):
            data = (radar.ICONS / language / f"{goal}.svg").read_bytes()
            assert b"<svg" in data[:2000], (language, goal)
            assert not re.search(rb"<script|onload=|javascript:|foreignObject|href=.http", data, re.I), (language, goal)


@pytest.mark.parametrize("size", [radar.DESKTOP, radar.PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("count", [3, 9, 12, 17])
def test_no_icon_covers_another_or_the_circle_and_all_are_inside_the_picture(size, count):
    centres = radar.icon_centres(count, size)
    left, top, width, height = radar.frame(count, size)
    half = size.icon / 2
    for k, (x, y) in enumerate(centres):
        assert left <= x - half and x + half <= left + width and top <= y - half and y + half <= top + height
        nearest = math.hypot(max(abs(x) - half, 0), max(abs(y) - half, 0))
        assert nearest >= size.radius + size.gap - 0.01, (count, k)
        for other_x, other_y in centres[k + 1:]:
            assert max(abs(x - other_x), abs(y - other_y)) >= size.icon, (count, k)


def test_the_picture_is_cut_close_so_no_empty_band_opens_round_it():
    for size in (radar.DESKTOP, radar.PHONE):
        left, top, width, height = radar.frame(9, size)
        centres = radar.icon_centres(9, size)
        assert min(y for _, y in centres) - size.icon / 2 - top <= 2
        assert top + height - max(y for _, y in centres) - size.icon / 2 <= 2


@pytest.mark.parametrize("size", [radar.DESKTOP, radar.PHONE], ids=["desktop", "phone"])
def test_the_figures_on_the_scale_stay_readable_on_the_narrowest_screen(size):
    _, _, width, _ = radar.frame(9, size)
    narrowest = 288 if size is radar.PHONE else 560  # a 320 px phone; the smallest computer window
    assert size.text * min(narrowest, size.widest) / width >= 11.9
    assert size.icon * min(narrowest, size.widest) / width >= (56 if size is radar.PHONE else 80)


def test_a_missing_figure_leaves_a_gap_and_is_never_drawn_as_zero():
    spokes = [radar.Spoke(g, str(g), str(g)) for g in (1, 3, 4, 5)]
    one = radar.Series("A", "#257de0", "solid", [50, None, 60, 70])
    html = radar.markup(spokes, [one], language="en", size=radar.DESKTOP, label="l", paper="#fff",
                        value_text=lambda spoke, series, value: f"{spoke.name}: {value}")
    assert html.count("<title>3: ") == 0 and "1: 50" in html
    assert radar._path(radar._shape(one, 0, radar.DESKTOP), 4).count("M") == 2  # no line through the gap


def test_every_icon_is_in_the_repository_and_not_only_on_this_computer():
    """A global ignore rule for *.svg kept the icons out of git: the live app would not have had them."""
    tracked = set(subprocess.run(["git", "ls-files", "assets/sdg"], cwd=ROOT, capture_output=True, text=True,
                                 check=True).stdout.split())
    for language in ("en", "da"):
        for goal in sdg_view.scored_goals(load()):
            assert f"assets/sdg/{language}/{goal}.svg" in tracked, (language, goal)


def test_every_score_says_what_it_is_out_of():
    """The cards read "46of 100" beside a bare "91" and "25": a reader could not tell the scale."""
    app = open_app("sdg")
    cards = {m.label: m for m in app.metric}
    for label in ("SDG index", "Highest goal", "Lowest goal"):
        assert re.fullmatch(r"\d+ of 100", cards[label].value), (label, cards[label].value)
    assert re.fullmatch(r"Place \d+ to \d+ of \d+", cards["SDG index"].delta)
    assert re.search(r"Typical municipality: \d+ of 100\. Scores within 2 points", cards["SDG index"].help)
    page = text(app)
    assert "Score for each goal, out of 100" in page
    assert "Score, out of 100" in page  # the column of the table behind a score


def test_the_page_shows_a_band_of_places_and_never_one_rank():
    """One exact rank ("Ranked 51 of 98") hid that 17 municipalities lie within 2 points of the middle."""
    app = open_app("sdg")
    shown = text(app) + "\n" + "\n".join(c.value for c in app.caption) + "\n" + "\n".join(
        m.value + (m.delta or "") for m in app.metric)
    assert not re.search(r"Ranked\s+\d+\s+of\s+\d+", shown)
    assert not re.search(r"Ranked\s+\d+\s+of\s+\d+", Path(sdg_view.__file__).read_text(encoding="utf-8"))
    assert "show a band of ranks" in shown or "shows a band of ranks" in shown
    data = load()
    note = sdg_view.limits_note(data)
    dim = pd.read_csv(GOLD / "dim_sdg_indicator.csv")
    goals = sorted(set(dim[dim.status == "used"].goal.astype(int)))
    assert f"covers {len(goals)} of the 17 goals" in note and note in shown
    assert "Samsø" in note and "Læsø" in note and "district heating" in note


def test_a_rank_band_holds_every_place_the_scores_within_two_points_could_take():
    scores = pd.Series([90.0, 80.0, 79.0, 78.5, 70.0, 60.0])
    assert sdg_view.rank_band(scores, 79.0) == (2, 4)  # 80, 79 and 78.5 tie; 90 is clear above
    assert sdg_view.rank_band(scores, 90.0) == (1, 1)
    assert sdg_view.rank_band(scores, 60.0) == (6, 6)
    assert sdg_view.near_middle(scores) == 3  # the median is 78.75: 80, 79 and 78.5 are within 2


def test_every_line_style_a_compared_area_can_get_is_drawn_on_the_radar():
    """The second and third compared areas are "longdash" and "longdashdot"; the radar knew neither and the
    page stopped with a KeyError as soon as two areas were compared (live, 21 December 2026)."""
    import theme
    styles = {"solid", "dot", "dashdot"} | {dash for _, dash, _ in theme.COMPARED}
    assert styles <= set(radar.DASHES), styles - set(radar.DASHES)


def test_the_goals_radar_draws_with_every_compared_area():
    app = open_app("sdg")
    app.selectbox(key="area").set_value("101").run()  # Copenhagen
    app.multiselect(key="vs").set_value(["751", "461", "851"][: theme_max()]).run()
    assert not app.exception
    assert any("Chart of Copenhagen" in m.value and "Aalborg" in m.value for m in app.markdown)


def theme_max() -> int:
    import theme
    return theme.MAX_COMPARED


def test_the_index_card_gives_the_band_of_places_in_a_short_line():
    """The card's line wrapped to four lines inside its rounded label; the detail is in the help and the note."""
    app = open_app("sdg")
    card = next(m for m in app.metric if m.label == "SDG index")
    assert re.fullmatch(r"Place \d+ to \d+ of \d+", card.delta or ""), card.delta
    assert "counted as equal" in (card.help or "") and "Typical municipality" in (card.help or "")


def test_the_radar_picture_stays_inside_its_block():
    """Streamlit pulls every markdown block up by 1rem to swallow a paragraph's trailing space; the radar ends in a
    picture, so its bottom icons (goals 7 and 8) overhung the block by 16 px until the picture took the 1rem back."""
    source = (Path(__file__).resolve().parents[1] / "radar.py").read_text()
    assert "margin:0 auto 1rem" in source
