"""Every chart has its figures as a table and a description, and each colour has one meaning."""

import re
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import pytest

import emissions
import theme
from test_app import go as open_page
from test_app import open_app


def test_a_line_chart_gives_one_row_per_month_and_one_column_per_series():
    months = pd.date_range("2020-01-01", periods=3, freq="MS")
    figure = go.Figure([go.Scatter(x=months, y=[1.0, 2.5, 3.0], name="A"),
                        go.Scatter(x=months, y=[4, 5, 6], name="B"),
                        go.Scatter(x=months, y=[0, 0, 0], mode="lines", hoverinfo="skip")])  # no name: decoration
    table = theme.figure_table(figure)
    assert list(table.columns) == ["Month", "A", "B"]
    assert table.iloc[0].tolist() == ["2020-03", "3", "6"]  # newest first, whole numbers whole
    assert table.iloc[2].tolist() == ["2020-01", "1", "4"]


def test_a_horizontal_bar_chart_is_keyed_by_its_categories_and_a_year_axis_runs_newest_first():
    bars = go.Figure(go.Bar(y=["North", "South"], x=[10.5, 20], name="Share", orientation="h"))
    assert theme.figure_table(bars).values.tolist() == [["North", "10.5"], ["South", "20"]]
    years = go.Figure(go.Scatter(x=[2018, 2019, 2020], y=[1, 2, 3], name="Value"))
    assert theme.figure_table(years)["Year"].tolist() == ["2020", "2019", "2018"]


def test_two_series_with_one_name_are_told_apart_and_an_unnamed_chart_has_no_table():
    figure = go.Figure([go.Scatter(x=[1, 2], y=[1, 2], name="Same"), go.Scatter(x=[1, 2], y=[3, 4], name="Same")])
    assert list(theme.figure_table(figure).columns[1:]) == ["Same (1)", "Same (2)"]
    assert theme.figure_table(go.Figure(go.Scatter(x=[1], y=[1]))) is None


@pytest.mark.parametrize("page", ["price", "economy", "homes", "tax"])
def test_the_pages_with_charts_offer_their_figures_as_a_table(page):
    app = open_app()
    open_page(app, page)
    assert any("Show as a table" in e.label for e in app.expander), page
    assert any("Chart of" in m.value and "sr-only" in m.value for m in app.markdown), page


def test_a_chart_with_a_table_of_its_own_gets_no_second_one():
    app = open_app()
    open_page(app, "profile")
    labels = [e.label for e in app.expander]
    # One each for the trends and distances panels and for every source of greenhouse gas estimates.
    assert labels.count("Show as a table") <= 2 + len(emissions.SOURCES)


def test_orange_means_the_first_compared_area_and_nothing_else():
    """Blue is the chosen area, orange the first area compared with it: nothing else reads the colour directly."""
    root = Path(theme.__file__).parent
    found = {p.name: len(re.findall(r"""\["other"\]""", p.read_text()))
             for p in root.glob("*.py") if p.name != "theme.py"}
    assert {k: v for k, v in found.items() if v} == {}
    assert ":orange[" not in "".join(p.read_text() for p in root.glob("*.py"))


def test_every_measure_has_a_history_or_a_stated_reason_for_none():
    """Adding a measure forces the decision: a trend for it, or the reason it has none."""
    import context
    import history
    import housing
    published = pd.read_csv(housing.GOLD / history.FACT, dtype={"area_code": str})
    have = set(published.indicator)
    every = {i.key for i in context.INDICATORS}
    assert not (have & set(history.NO_HISTORY))
    assert have | set(history.NO_HISTORY) == every, sorted(every - have - set(history.NO_HISTORY))


def test_the_modules_that_are_dropped_after_a_push_are_the_modules_the_app_imports():
    """A module missing from the list would run stale after a push (the host updates in place)."""
    import ast
    root = Path(theme.__file__).parent
    tree = ast.parse((root / "app.py").read_text())
    ours = next(ast.literal_eval(n.value) for n in tree.body
                if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_OURS")
    local = {p.stem for p in root.glob("*.py")}
    imported = set()
    for module in root.glob("*.py"):
        if module.name in ("app.py", "pipeline.py", "extract.py", "reference.py", "reference_jobs.py"):
            continue
        for node in ast.walk(ast.parse(module.read_text())):
            names = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else (
                [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module else [])
            imported |= {n for n in names if n in local}
    needed = {m for m in imported if m not in ("app",)}
    assert needed <= set(ours), sorted(needed - set(ours))


def test_a_line_drawn_in_pieces_is_one_column_of_the_table():
    """The land tax line breaks at the 2024 reform; its table read "Copenhagen (1), Copenhagen (2)" (audit, 22 Dec 2026)."""
    figure = go.Figure()
    figure.add_scatter(x=[2021, 2022, 2023], y=[3.4, 3.4, 3.4], name="Copenhagen")
    figure.add_scatter(x=[2024, 2025], y=[5.1, 5.1], name="Copenhagen")
    figure.add_scatter(x=[2021, 2024], y=[2.0, 2.5], name="Denmark")
    table = theme.figure_table(figure)
    assert list(table.columns) == ["Year", "Copenhagen", "Denmark"] and len(table) == 5
    twice = go.Figure()
    twice.add_scatter(x=[1, 2], y=[1, 2], name="A")
    twice.add_scatter(x=[1, 2], y=[3, 4], name="A")
    assert list(theme.figure_table(twice).columns)[1:] == ["A (1)", "A (2)"]
