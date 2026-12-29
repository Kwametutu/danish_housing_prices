"""The Danish page is complete: every text has its Danish, and no English is left on it."""

import ast
import json
import re
import string
import sys
from pathlib import Path

import pytest
from google.protobuf.json_format import MessageToDict
from streamlit.testing.v1 import AppTest

import housing
import i18n
import views

ROOT = Path(__file__).resolve().parent.parent
DANISH = json.loads((ROOT / "locales" / "da.json").read_text(encoding="utf-8"))
# Danish that is spelt as the English: names, codes and units.
SAME = {
    "Bornholm", "DMI", "Energinet", "Natura 2000", "BBR", "borger.dk", "Tjek dit net", "km",
    "°C", "%", "Natura %", "Natura, %", "Metro", "%{{text}}<br>{kind}<extra></extra>", "%{{text}}<br>{kind}<br>%{{customdata}}<extra></extra>", "Portal", "Finans Danmark", "Statistics Denmark", "Danmarks Nationalbank",
    "Danmarks Miljøportal", "Inflation", "Index", "EN", "DA", "Klimadatastyrelsen",
    "{name}: {value}", "{first}-{last}", " °C", " mm", "Data", "mm", "Gigabit %",
    "Danmarks Miljøportal, Natura 2000", "Energinet, Energi Data Service", "Score", "Test",
    "%{{y}}: %{{x:,.0f}} {unit}<extra></extra>",
}
# Names of licences and models that keep their dot in Danish too.
DOTTED = re.compile(r"CC BY 4\.0|CC 4\.0 BY|Permissive 2\.0|Apache 2\.0|RCP\d\.\d|PM2\.5|v\d+[a-z]?")


# --- every text the code shows has its Danish ----------------------------------------------

def _calls() -> list[tuple[str, int, str | None, ast.AST, ast.Call]]:
    """Every call of ``t`` or ``mark`` in the app's modules: (file, line, ctx, first argument)."""
    found = []
    for path in sorted(ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name not in ("t", "mark"):
                continue
            ctx = next((k.value.value for k in node.keywords
                        if k.arg == "ctx" and isinstance(k.value, ast.Constant)), None)
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                ctx = node.args[1].value
            found.append((path.name, node.lineno, ctx, node.args[0], node))
    return found


def _literals(node: ast.AST) -> list[str]:
    """The texts an argument can be: a literal, or either side of ``a if b else c``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _literals(node.body) + _literals(node.orelse)
    return []


def used_keys() -> set[str]:
    return {i18n.key_of(text, ctx) for _, _, ctx, first, _ in _calls() for text in _literals(first)}


def test_no_text_is_built_with_an_f_string_inside_t():
    """A sentence with figures is one template with named places, so Danish can order it."""
    bad = [f"{file}:{line}" for file, line, _, first, _ in _calls()
           if isinstance(first, (ast.JoinedStr, ast.BinOp))]
    assert not bad, bad


def test_every_text_the_code_shows_has_its_danish():
    missing = sorted(used_keys() - set(DANISH))
    assert not missing, f"{len(missing)} without Danish, first: {missing[:10]}"


def test_every_danish_text_is_used():
    unused = sorted(set(DANISH) - used_keys())
    assert not unused, f"{len(unused)} unused, first: {unused[:10]}"


def _places(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_each_danish_text_has_the_places_of_its_english_and_no_other():
    wrong = {key: value for key, value in DANISH.items()
             if _places(i18n.english_of(key)) != _places(value)}
    assert not wrong, wrong


def test_a_template_is_filled_with_the_places_it_has():
    """A value passed under a name the template lacks is a figure the reader never sees."""
    bad = []
    for file, line, _, first, call in _calls():
        given = {k.arg for k in call.keywords if k.arg not in ("ctx", None)}
        if any(k.arg is None for k in call.keywords):  # **values: checked where they are built
            continue
        for text in _literals(first):
            if given and given != _places(text):
                bad.append(f"{file}:{line}: {sorted(given ^ _places(text))}")
    assert not bad, bad


def test_no_danish_text_is_left_as_its_english():
    same = sorted(key for key, value in DANISH.items()
                  if value == i18n.english_of(key) and value not in SAME)
    assert not same, same


def test_the_danish_has_no_dashes_and_no_stray_spaces():
    def edges(text: str) -> tuple[bool, bool]:
        return text.startswith(" "), text.endswith(" ")

    bad = [value for key, value in DANISH.items()
           if re.search("[–—]", value) or edges(value) != edges(i18n.english_of(key))]
    assert not bad, bad


# --- numbers and dates in Danish -----------------------------------------------------------

def test_danish_numbers_dates_and_quarters():
    with i18n.using("da"):
        assert i18n.number(1234.5, 1) == "1.234,5"
        assert i18n.number(30, 0) == "30"
        assert housing.signed(3.4, 1) == "+3,4 %"
        assert housing.signed(-0.3) == "0 %"
        assert housing.fmt(1234567, "{:,.0f}") == "1.234.567"
        assert i18n.day("2026-09-18") == "18. september 2026"
        assert i18n.quarter(2026, 2) == "2. kvt. 2026"
        assert i18n.period("2025 Q4 to 2026 Q3") == "4. kvt. 2025 til 3. kvt. 2026"
        assert i18n.t("{rate:.2f}%", rate=1.5) == "1,50 %"
        assert i18n.t(" The last update revised {count:,} earlier figures.", count=1200) == (
            " Den seneste opdatering reviderede 1.200 tidligere tal.")


def test_english_numbers_are_as_before():
    assert i18n.number(1234.5, 1) == "1,234.5"
    assert housing.signed(3.4, 1) == "+3.4%"
    assert i18n.day("2026-09-18") == "18 September 2026"
    assert i18n.quarter(2026, 2) == "2026 Q2"
    assert i18n.t("{rate:.2f}%", rate=1.5) == "1.50%"
    assert i18n.t(" The last update revised {count:,} earlier figures.", count=1200) == (
        " The last update revised 1,200 earlier figures.")


def test_a_whole_number_is_written_whole_in_both_languages():
    """A figure whose decimals are all zero loses them: 7 µg/m³ and 41%, never 7.0 or 41.0% (Albert, 29 December 2026)."""
    assert i18n.number(16822.0, 1) == "16,822"
    assert i18n.number(7.0, 1) == "7"
    assert i18n.number(6.96, 1) == "7"
    assert i18n.number(6.94, 1) == "6.9"
    assert i18n.t("{rate:.2f}%", rate=41.0) == "41%"
    assert housing.signed(5.0, 1) == "+5%"
    assert housing.fmt(2.0, "{:.1f}% of dwellings") == "2% of dwellings"
    with i18n.using("da"):
        assert i18n.number(16822.0, 1) == "16.822"
        assert i18n.number(7.0, 2) == "7"
        assert i18n.t("{rate:.2f}%", rate=2.0) == "2 %"
    # Table cells: the grid's own printf would write 3.0; theme.figure writes each cell, keeping a small change's sign.
    import theme
    assert [theme.figure(v, "%.1f") for v in (3.0, 0.04, 71.9)] == ["3", "0", "71.9"]
    assert [theme.figure(v, "%+.1f") for v in (-0.5, -0.02, 5.0)] == ["-0.5", "0", "+5"]
    assert theme.figure(None, "%.1f") == theme.MISSING
    with theme.i18n.using("da"):  # the i18n theme holds: a page run in another test may have reloaded the module
        assert theme.figure(71.9, "%.1f") == "71,9"
    # A version number is not a figure; licence names never pass through the number helpers.
    assert i18n.whole("data version v5.13.0") == "data version v5.13.0"


def test_a_missing_danish_text_falls_back_to_english_and_is_recorded():
    i18n.MISSING.clear()
    with i18n.using("da"):
        assert i18n.t("No such text here") == "No such text here"
    assert i18n.MISSING == {"No such text here"}
    i18n.MISSING.clear()


# --- every page in Danish ------------------------------------------------------------------

def _walk(node):
    yield node
    for child in getattr(node, "children", {}).values():
        yield from _walk(child)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def page_text(app) -> list[str]:
    """Every text a reader can see on the page: words, labels, help, options and charts."""
    seen = []
    for node in _walk(app._tree):
        proto = getattr(node, "proto", None)
        if proto is None or node.type in ("html",):
            continue
        found = MessageToDict(proto)
        for text in _strings(found):
            if text.startswith("{") and '"data"' in text:  # a chart's specification
                seen += [s for s in _strings(json.loads(text))]
            else:
                seen.append(text)
    for frame in app.dataframe:
        seen += [str(c) for c in frame.value.columns]
    return seen


def _english_left(seen: list[str]) -> list[str]:
    """English sentences of the locale file found on the page."""
    page = "\n".join(seen)
    danish = "\n".join(DANISH.values())
    left = []
    for key, value in DANISH.items():
        english = i18n.english_of(key)
        if value == english:
            continue
        for literal, *_ in string.Formatter().parse(english):
            piece = literal.strip(" *.,:;()")
            if len(piece) >= 18 and piece.count(" ") >= 2 and piece not in danish and piece in page:
                left.append(piece)
    return left


def _english_decimals(seen: list[str]) -> list[str]:
    bad = []
    for text in seen:
        plain = re.sub(r"<[^>]+>|\]\([^)]*\)|https?://\S+", " ", text)
        plain = DOTTED.sub(" ", plain)
        bad += re.findall(r"(?<![\w.,])\d+\.\d{1,2}(?![\d\w])", plain)
    return bad


def danish_app(area: str):
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["lang"] = "da"
    app.run()
    assert not app.exception
    app.selectbox(key="area").set_value(area).run()
    return app


PAGES = [(view, area) for view in views.VIEWS for area in ("101", "07", "000")]


@pytest.mark.parametrize("view, area", PAGES)
def test_every_page_reads_in_danish(view, area):
    app = danish_app(area)
    i18n_now = sys.modules["i18n"]
    i18n_now.MISSING.clear()
    app.session_state["view"] = view
    app.run()
    assert not app.exception, (view, area)
    shown = [page_text(app)]
    variants = {"nature": ("part", ["weather", "future"]), "profile": ("for", ["all"])}
    if view in variants:
        widget, values = variants[view]
        for value in values:
            control = app.segmented_control(key=widget) if view == "nature" else app.pills(key=widget)
            control.set_value(value).run()
            assert not app.exception, (view, area, value)
            shown.append(page_text(app))
    seen = [text for part in shown for text in part]
    assert not sys.modules["i18n"].MISSING, sorted(sys.modules["i18n"].MISSING)[:10]
    assert not _english_left(seen), _english_left(seen)[:10]
    assert not _english_decimals(seen), _english_decimals(seen)[:10]


def test_the_language_switch_keeps_every_choice_and_the_address():
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    app.selectbox(key="area").set_value("370").run()
    app.radio(key="type").set_value("2103").run()
    app.session_state["view"] = "tax"
    app.run()
    app.segmented_control(key=i18n.SWITCH).set_value("da").run()
    assert not app.exception
    assert app.selectbox(key="area").value == "370"
    assert app.session_state["view"] == "tax"
    assert app.query_params["lang"] in ("da", ["da"])
    assert any(m.value.startswith("#### Hvad du betaler i skat") for m in app.markdown)
    app.segmented_control(key=i18n.SWITCH).set_value("en").run()
    assert not app.exception
    assert app.selectbox(key="area").value == "370"
    assert any(m.value.startswith("#### What you pay in tax") for m in app.markdown)


def test_the_drop_down_names_areas_in_danish_and_the_address_in_english():
    # The app reloads its modules when a test runs it, so take the ones now loaded.
    now, language = sys.modules["views"], sys.modules["i18n"]
    data = now.load(now.data_version())
    with language.using("da"):
        assert now.shown_option(data, "101") == "København (Hovedstadsområdet) · 101"
        assert now.shown_option(data, "400") == "Bornholm (kommune) · 400"
        assert now.shown_option(data, "07") == "Hele Fyn"
    assert now.option(data, "101") == "Copenhagen (Greater Copenhagen) · 101"
    assert now.bare_option(data, "101") == "Copenhagen (Greater Copenhagen)"


def test_a_danish_link_holds_the_english_names_and_opens_the_same_page():
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params.update({"lang": "da", "view": "Taxes", "area": "Odense (Funen)", "type": "Flats"})
    app.run()
    assert not app.exception
    assert app.session_state["view"] == "tax"
    assert app.selectbox(key="area").value == "461"
    app.session_state["view"] = "price"
    app.run()
    assert app.radio(key="type").value == "2103"
    assert "Odense" in str(app.query_params["area"])


def test_a_danish_link_keeps_every_compared_area_in_the_address():
    """A shared Danish comparison lost its areas: the address was emptied, and only the last one was read."""
    app = AppTest.from_file("../app.py", default_timeout=90)
    compared = ["Odense (Funen) · 461", "Aarhus (East Jutland) · 751"]
    app.query_params.update({"lang": "da", "view": "Taxes", "vs": compared})
    app.run()
    assert not app.exception
    assert app.multiselect(key="vs").value == ["461", "751"]
    assert list(app.query_params["vs"]) == compared


def test_a_link_shared_before_a_rename_still_opens_its_areas():
    """Århus became Aarhus on 22 Dec 2026: links shared earlier are read by the number after the dot."""
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params.update({"view": "Taxes", "area": "Århus (East Jutland) · 751",
                             "vs": ["Odense (Funen) · 461", "Århus (East Jutland) · 751"]})
    app.run()
    assert not app.exception
    assert app.selectbox(key="area").value == "751"
    assert app.multiselect(key="vs").value == ["461"]  # the chosen area itself is not compared with itself
    app.multiselect(key="vs").set_value([]).run()
    assert "vs" not in app.query_params
