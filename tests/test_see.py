"""The page's frame: a place is weighed on three sides, Social, Environmental, Economic."""

import context
import see
import theme
from test_app import go, open_app, text


def test_every_measure_belongs_to_exactly_one_of_the_three_sides():
    listed = [domain for _, _, _, domains in see.SIDES.values() for domain in domains]
    assert sorted(listed) == sorted(context.DOMAINS)


def test_the_three_sides_spell_see_in_that_order():
    names = [name for name, _, _, _ in see.SIDES.values()]
    assert names == ["Social", "Environmental", "Economic"]
    assert "".join(name[0] for name in names) == "SEE"


def test_every_badge_letter_is_drawn_to_fill_its_square():
    for name, _, _, _ in see.SIDES.values():
        width, height, outline = see.LETTERS[name[0]]
        svg = theme.letter(name[0])
        assert f'viewBox="0 0 {width} {height}"' in svg and 'preserveAspectRatio="none"' in svg
        assert outline.startswith("M") and outline.endswith("Z")


def test_the_header_offers_the_three_sides():
    header = next(m.value for m in open_app().markdown if 'class="hero"' in m.value)
    assert "SEE before you buy a home" in header
    for name, _, covers, _ in see.SIDES.values():
        assert name[1:] in header and covers in header


def test_the_area_profile_is_laid_out_side_by_side_in_that_order():
    app = open_app()
    app.selectbox(key="area").set_value("461").run()
    go(app, "profile")
    page = text(app)
    places = [page.index(f'class="side" id="{key}"') for key in see.SIDES]
    assert places == sorted(places)
