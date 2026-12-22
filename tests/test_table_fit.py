"""A desktop table writes a missing figure as an em dash and gives every column room for its figures.

Found on 21 December 2026 in the area profile's table (1280 px, Everything, Table): Denmark's flood-zone
cell read "None" in grey (the grid's own word for a null) and the Denmark column was cut off at the edge.
"""

import pandas as pd

import theme
from test_app import go, open_app


def frame() -> pd.DataFrame:
    return pd.DataFrame({
        "Measure": ["Land in the 2150 flood zone, % of area", "Income tax, %"],
        "Section": ["Climate", "Money"],
        "Copenhagen": [3.0, 23.4],
        "Denmark": [None, 300.11],
    })


def drawn(monkeypatch, data: pd.DataFrame, **kwargs) -> dict:
    """What `theme.table` hands to the grid on a computer."""
    seen = {}
    monkeypatch.setattr(theme.device, "phone", lambda: False)
    monkeypatch.setattr(theme.st, "caption", lambda *a, **k: None)
    monkeypatch.setattr(theme.st, "dataframe", lambda data, **k: seen.update(data=data, **k))
    theme.table(data, **kwargs)
    return seen


def test_the_grid_is_told_to_write_an_em_dash_where_a_figure_is_missing(monkeypatch):
    seen = drawn(monkeypatch, frame())
    assert seen["placeholder"] == "—"  # without it the grid writes "None"
    assert pd.api.types.is_numeric_dtype(seen["data"]["Denmark"])  # still a number, so a click sorts it


def test_every_dataframe_a_page_draws_names_the_missing_marker():
    from pathlib import Path
    import re
    for path in sorted(Path(theme.__file__).parent.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for place in (m.start() for m in re.finditer(r"st\.dataframe\(", text)):
            call = text[place:text.index("\n\n", place)] if "\n\n" in text[place:] else text[place:]
            assert "placeholder=" in call[:600], f"{path.name}: a grid that would write None"


def test_every_column_is_wide_enough_for_its_longest_figure_and_its_heading():
    formats = {"Denmark": "localized"}
    widths = theme.content_widths(frame(), formats)
    for column in ("Copenhagen", "Denmark"):
        longest = max(len(str(column)[:theme.HEAD_CHARS]),
                      *(len(theme._phone_cell(v, column, formats, ())) for v in frame()[column]))
        assert widths[column] >= longest * theme.CHAR_PX, (column, widths[column])


def profile_like(areas: int) -> pd.DataFrame:
    heads = ["Copenhagen", "Århus", "Odense", "Aalborg"][:areas] + ["Denmark", "Rank of 98", "Higher than, %"]
    wide = pd.DataFrame({h: [674381.0 if h == "Copenhagen" else 381363.0, 6044001.0 if h == "Denmark" else 22.5, 0.47]
                         for h in heads})
    wide.insert(0, "Section", ["Daily life and safety", "People", "Climate and energy"])
    wide.insert(0, "Measure", ["Net moves from the rest of Denmark, per 1,000 residents", "Income tax, %", "Cars"])
    return wide


def test_the_profile_table_with_four_areas_fits_a_laptop_and_the_name_keeps_its_room():
    wide = profile_like(4)
    widths = theme.content_widths(wide, {c: "localized" for c in wide.columns[2:-2]}, bars=("Higher than, %",))
    assert sum(widths.values()) <= theme.GRID_BUDGET, widths
    assert widths["Measure"] >= theme.MEASURE_MIN
    assert all(widths[c] >= len("6,044,001") * theme.CHAR_PX for c in ("Copenhagen", "Denmark")), widths


def test_text_columns_give_way_before_a_figure_is_cut():
    wide = profile_like(4)
    widths = theme.content_widths(wide, {c: "localized" for c in wide.columns[2:-2]}, bars=("Higher than, %",))
    assert widths["Section"] < len("Daily life and safety") * theme.CHAR_PX + theme.CELL_PAD or widths["Measure"] == theme.MEASURE_MIN


def test_a_table_with_few_columns_keeps_the_grids_own_widths(monkeypatch):
    seen = drawn(monkeypatch, frame().iloc[:, :3])
    assert all(c["width"] in ("small", "medium", "large") for c in seen["column_config"].values())
    seen = drawn(monkeypatch, profile_like(4))
    assert all(isinstance(c["width"], int) for c in seen["column_config"].values())


def test_the_waste_stability_table_shows_all_six_columns_at_a_laptop_width(monkeypatch):
    app = open_app()
    go(app, "circular")
    table = next(d.value for d in app.dataframe if "Municipalities that pass" in d.value.columns)
    widths = theme.content_widths(table, {})
    assert len(table.columns) == 6 and sum(widths.values()) <= theme.GRID_BUDGET, widths


def every_measure() -> pd.DataFrame:
    """The profile table at its widest: every measure, four places and Denmark, rank and bar."""
    import context
    labels = [f"{i.label}, {i.unit}" if i.unit else i.label for i in context.INDICATORS]
    figures = {name: [309506.0] * len(labels) for name in ("Copenhagen", "Århus", "Odense", "Aalborg", "Denmark")}
    return pd.DataFrame({"Measure": labels, "Section": [context.DOMAINS[i.domain] for i in context.INDICATORS],
                         **figures, "Rank of 98": [22] * len(labels), "Higher than, %": [78] * len(labels)})


def test_a_name_too_long_for_its_column_wraps_and_is_never_cut(monkeypatch):
    """At 1280 px the Measure column read "Population change in five years, 9": the grid cut every long name."""
    data = every_measure()
    seen = drawn(monkeypatch, data, formats={c: "localized" for c in data.columns[2:7]}, bars={"Higher than, %": (0, 100)})
    assert seen.get("row_height", 0) > 64  # the grid wraps only rows taller than 4rem
    widths = {c: seen["column_config"][c]["width"] for c in data.columns}
    assert sum(widths.values()) <= theme.GRID_BUDGET
    for column in ("Measure", "Section"):
        worst = max(data[column], key=lambda v: theme.wrapped_lines(v, widths[column]))
        assert theme.wrapped_lines(worst, widths[column]) <= theme.WRAP_LINES, (column, worst, widths[column])


def test_a_table_of_short_names_keeps_rows_of_one_line(monkeypatch):
    seen = drawn(monkeypatch, frame())
    assert "row_height" not in seen


def test_wrapped_rows_keep_in_view_as_many_rows_as_the_page_asked_for(monkeypatch):
    """The profile asks for 12 rows of 35 px; with rows of 66 px that height showed six and scrolled."""
    data = every_measure().head(12)
    seen = drawn(monkeypatch, data, formats={c: "localized" for c in data.columns[2:7]},
                 bars={"Higher than, %": (0, 100)}, height=38 + 35 * 12)
    assert seen["row_height"] == theme.WRAP_ROW and seen["height"] == 38 + theme.WRAP_ROW * 12
