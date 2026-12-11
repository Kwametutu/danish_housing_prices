"""The page around the figures: the two-level menu, the header and the footer."""

import pytest
from streamlit.testing.v1 import AppTest

import views
from test_app import go, load, open_app, text


def test_every_page_sits_under_exactly_one_section_in_menu_order():
    """The menu hides the other sections' pages by position, so the order must match."""
    listed = [view for _, _, pages in views.SECTIONS.values() for view in pages]
    assert listed == list(views.VIEWS)


def test_choosing_a_section_opens_its_first_page():
    app = open_app()
    for key, (_, _, pages) in reversed(views.SECTIONS.items()):
        app.segmented_control(key="section").set_value(key).run()
        assert not app.exception
        assert app.session_state["view"] == pages[0], key


@pytest.mark.parametrize("view", list(views.VIEWS))
def test_the_section_shown_is_the_one_holding_the_page(view):
    app = go(open_app(), view)
    assert view in views.SECTIONS[app.session_state["section"]][2]


def opened_by(link: str):
    app = AppTest.from_file("../app.py", default_timeout=90)
    app.query_params["view"] = link
    app.run()
    assert not app.exception
    return app


def test_a_link_to_a_page_opens_it_under_its_section():
    app = opened_by(views.VIEWS["tax"])
    assert app.session_state["view"] == "tax"
    assert app.session_state["section"] == "costs"


@pytest.mark.parametrize("old, view", [
    ("Prices", "price"), ("🏠 Prices", "price"), ("Economy", "economy"), ("📈 Economy", "economy"),
])
def test_a_link_with_a_page_s_earlier_name_still_opens_it(old, view):
    assert opened_by(old).session_state["view"] == view


def test_the_header_says_how_far_the_figures_reach():
    data = load()
    newest = data.m2[data.m2.price_per_m2.notna()].sort_values(["year", "quarter"]).iloc[-1]
    header = next(m.value for m in open_app().markdown if 'class="hero"' in m.value)
    assert f"Prices to {newest.year} Q{newest.quarter}" in header
    assert f"{len(data.towns)} municipalities" in header


@pytest.mark.parametrize("view", ["price", "buy", "sources"])
def test_every_page_ends_with_the_qidcas_logo_motto_and_sources(view):
    app = go(open_app(), view)
    footer = next(m.value for m in app.markdown if 'class="foot"' in m.value)
    assert 'alt="Qidcas partners"' in footer and "data:image/svg+xml;base64," in footer
    plain = footer.replace("<b>", "").replace("</b>", "")
    for word in ("Question", "Investigate", "Discover", "Communicate", "Act", "Sustain"):
        assert word in plain
    assert "Finans Danmark" in footer and "Statistics Denmark" in footer
    assert "?view=Sources" in footer


def test_nothing_in_the_footer_reads_as_code():
    """Markdown turns an indented line of HTML into a code block."""
    footer = next(m.value for m in open_app().markdown if 'class="foot"' in m.value)
    assert "\n    " not in footer and "\n\n" not in footer
    assert "{" not in text(open_app()).split('class="foot"')[1]
