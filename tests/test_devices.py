"""The dashboard on phones and tablets: found in the device audit of 17 December 2026 (320-1180 px), each with a planted fault."""

import re

import numpy as np
import pandas as pd
import pytest

import by_postcode
import device
import finder
import i18n
import theme
import views

def touch_css() -> str:
    """The rules for coarse pointers and small screens (empty before they existed)."""
    start = theme.CSS.find("@media (pointer: coarse)")
    return "" if start < 0 else theme.CSS[start:theme.CSS.index("/* A table on a phone")]


def _rgb(colour: str) -> tuple[int, int, int]:
    if len(colour) == 4:  # #fff
        colour = "#" + "".join(c * 2 for c in colour[1:])
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _ratio(one: str, other: str) -> float:
    def light(rgb):
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in rgb)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    a, b = light(_rgb(one)), light(_rgb(other))
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


# --- the menu: five sections in four columns put "Buying guide" on a row of its own, at every width ----------

def _sections_css(css: str) -> tuple[int, str]:
    base = re.search(r"\.st-key-section \[data-testid='stButtonGroup'\] > div \{[^}]*grid-template-columns: "
                     r"repeat\((\d+),", css)
    phone = css[css.index("@media (max-width: 640px)"):css.index("@media (max-width: 360px)")]
    return int(base.group(1)), phone


def check_the_menu_has_a_column_per_section(css: str) -> None:
    columns, phone = _sections_css(css)
    sections = len(views.SECTIONS)
    assert columns == sections, f"{sections} sections in {columns} columns"
    # On a phone: three above two, the grid of six columns filled exactly by spans of 2 and of 3.
    grid = int(re.search(r"stButtonGroup'\] > div \{ grid-template-columns: repeat\((\d+),", phone).group(1))
    first = int(re.search(r"nth-child\(-n\+(\d+)\) \{ grid-column: span (\d+)", phone).group(1))
    span_first = int(re.search(r"nth-child\(-n\+\d+\) \{ grid-column: span (\d+)", phone).group(1))
    span_rest = int(re.search(r"nth-child\(n\+\d+\) \{ grid-column: span (\d+)", phone).group(1))
    assert first * span_first == grid and (sections - first) * span_rest == grid, (first, span_first, span_rest)


def test_the_menu_has_a_column_per_section_and_the_phone_menu_fills_two_rows():
    check_the_menu_has_a_column_per_section(theme.CSS)


def test_a_menu_of_four_columns_is_caught():
    broken = theme.CSS.replace("repeat(5, minmax(0, 1fr));\n  border-bottom", "repeat(4, minmax(0, 1fr));\n  border-bottom")
    assert broken != theme.CSS
    with pytest.raises(AssertionError, match="5 sections in 4 columns"):
        check_the_menu_has_a_column_per_section(broken)


# --- the chosen page pill: blue text on its blue pill ------------------------------------------------------------

def check_the_chosen_pill_is_white(css: str) -> None:
    generic = css.index("button[data-variant][aria-checked='true'] p,")
    pill = re.search(r"\.st-key-view button\[data-variant='segmented_control'\]\[aria-checked='true'\] p \{ "
                     r"color: (#\w{3,6}) !important; \}", css)
    assert pill, "the chosen page pill has no text colour of its own"
    assert css.index(pill.group(0)) > generic, "the generic chosen-segment colour comes after the pill's"
    background = re.search(r"\.st-key-view button\[aria-checked='true'\] \{ background: (#\w{6})", css).group(1)
    assert _ratio(pill.group(1), background) >= 4.5, _ratio(pill.group(1), background)


def test_the_chosen_page_pill_reads_white_on_blue():
    check_the_chosen_pill_is_white(theme.CSS)


def test_a_blue_on_blue_pill_is_caught():
    with pytest.raises(AssertionError):
        check_the_chosen_pill_is_white(re.sub(r"(\.st-key-view button\[data-variant='segmented_control'\]"
                                               r"\[aria-checked='true'\] p \{ color: )#fff", r"\1#1c64b4", theme.CSS))
    with pytest.raises(AssertionError, match="no text colour"):
        check_the_chosen_pill_is_white(theme.CSS.replace(
            ".st-key-view button[data-variant='segmented_control'][aria-checked='true'] p", ".gone"))


# --- tap targets: 44 px on a phone or a tablet ----------------------------------------------------------------

CONTROLS = (
    "[data-testid='stButtonGroup'] button", "[data-testid^='stBaseButton']", "[data-testid='stPopover'] button",
    "[data-testid='stNumberInputStepUp']", "[data-testid='stSelectbox'] [role='group']",
    "[data-testid='stSelectbox'] input", "[data-testid='stMultiSelect'] input", "[data-testid='stSelectbox'] button",
    "[data-testid='stNumberInputField']",
    "[data-testid='stRadioOption']", "[data-testid='stCheckbox'] label", "[data-testid='stExpander'] summary",
    ".st-key-view [data-testid='stButtonGroup'] button",
)


def check_every_control_is_44_px(css: str) -> None:
    for selector in CONTROLS:
        rule = re.search(re.escape(selector) + r"[^{]*\{([^}]*)\}", css)
        assert rule, f"no touch rule for {selector}"
        height = re.search(r"min-height:\s*(\d+)px", rule.group(1))
        assert height and int(height.group(1)) >= 44, f"{selector}: {rule.group(1).strip()[:60]}"
    handle = re.search(r"\[style\*='position: absolute'\]::after \{([^}]*)\}", css).group(1)
    assert 12 + 2 * int(re.search(r"inset:\s*-(\d+)px", handle).group(1)) >= 44, handle  # the 12 px handle
    assert int(re.search(r"stSlider'\] \[data-orientation='horizontal'\] \{ min-height: (\d+)px", css).group(1)) >= 44
    # the small help mark keeps its 16 px look and reaches 44 px with padding (16 + 2 x 14)
    # (only the help mark: a real button with help text keeps its own size)
    mark = re.search(r"stTooltipHoverTarget'\] button:not\(\[data-testid\^='stBaseButton'\]\) \{([^}]*)\}", css).group(1)
    assert 16 + 2 * int(re.search(r"padding:\s*(\d+)px", mark).group(1)) >= 44, mark


def test_every_control_is_44_px_high_on_touch_screens():
    check_every_control_is_44_px(touch_css())


def test_a_control_under_44_px_is_caught():
    with pytest.raises(AssertionError, match="stRadioOption"):
        check_every_control_is_44_px(touch_css().replace(
            "[data-testid='stRadioOption'], [data-testid='stCheckbox'] label { min-height: 44px",
            "[data-testid='stRadioOption'], [data-testid='stCheckbox'] label { min-height: 22px"))
    with pytest.raises(AssertionError, match="no touch rule"):
        check_every_control_is_44_px(touch_css().replace("stExpander'] summary", "stGone'] summary"))


# --- which screen is a phone --------------------------------------------------------------------------------

@pytest.mark.parametrize("agent, phone", [
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1", True),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36", True),
    ("Mozilla/5.0 (Linux; Android 13; SM-X700) AppleWebKit/537.36 Chrome/126.0 Safari/537.36", False),
    ("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1", False),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15", False),
    ("", False),
])
def test_a_phone_is_known_by_its_agent(monkeypatch, agent, phone):
    monkeypatch.setattr(device, "agent", lambda: agent.lower())
    assert device.phone() is phone
    assert (device.map_width() < 400) is phone


# --- a table on a phone ------------------------------------------------------------------------------------

class Drawn:
    """What ``phone_table`` writes: the HTML tables, and whether the rest sit under "More columns"."""

    def __init__(self, monkeypatch):
        self.tables, self.popover = [], 0
        monkeypatch.setattr(device, "phone", lambda: True)
        monkeypatch.setattr(theme.st, "markdown", lambda body, **kw: self.tables.append(body))
        monkeypatch.setattr(theme.st, "caption", lambda *a, **k: None)
        outer = self

        class Popover:
            def __enter__(self):
                outer.popover += 1

            def __exit__(self, *a):
                return False
        monkeypatch.setattr(theme.st, "popover", lambda *a, **k: Popover())

    def heads(self, place: int) -> list[str]:
        return re.findall(r"<th scope='col'>(.*?)</th>", self.tables[place])


FRAME = pd.DataFrame({
    "Municipality": ["Aabenraa", "Albertslund & Co", "Herning"],
    "DKK per m²": [14210.0, 28940.5, np.nan],
    "1 year, %": [3.14, -0.5, 1.0],
    "Sold": [1234, 56, 7],
    "Index": [101.25, 99.5, 100.0],
    "Share, %": [12.5, 80.0, 40.0],
    "Link": ["https://example.org/a", "javascript:alert(1)", None],
})
FORMATS = {"DKK per m²": "localized", "1 year, %": "%+.1f", "Sold": "localized", "Index": "%.1f"}


def check_a_phone_table_fits(drawn: Drawn, frame: pd.DataFrame) -> None:
    assert len(drawn.heads(0)) <= 5, drawn.heads(0)  # the name and up to four figures
    seen = {h for place in range(len(drawn.tables)) for h in drawn.heads(place)}
    assert seen == {html_head for html_head in map(lambda c: c.replace("&", "&amp;"), frame.columns)}, "a column is lost"
    for place in range(1, len(drawn.tables)):
        assert drawn.heads(place)[0] == frame.columns[0], "a later set does not repeat the row's name"
    assert drawn.popover == (1 if len(drawn.tables) > 1 else 0)


def test_a_phone_table_shows_the_name_and_a_few_columns_and_the_rest_under_more_columns(monkeypatch):
    drawn = Drawn(monkeypatch)
    theme.phone_table(FRAME, FORMATS, links=("Link",), shade={1: "area"}, bars={"Share, %": (0, 100)})
    check_a_phone_table_fits(drawn, FRAME)
    assert len(drawn.tables) >= 2
    first = drawn.tables[0]
    assert "<td>14,210</td>" in first and "<td>—</td>" in first, "figures grouped; a missing one a dash"
    assert "+3.1" in first and "-0.5" in first
    assert 'class="area"' in first and 'class=""' in first
    assert "Albertslund &amp; Co" in first, "text is escaped"
    joined = "".join(drawn.tables)
    assert 'href="https://example.org/a"' in joined and "javascript:" not in joined
    assert "background-size:12% 100%" in joined and "background-size:80% 100%" in joined


def test_a_phone_table_writes_figures_in_danish_in_danish(monkeypatch):
    drawn = Drawn(monkeypatch)
    with i18n.using("da"):
        theme.phone_table(FRAME, FORMATS)
    assert "<td>14.210</td>" in drawn.tables[0] and "+3,1" in drawn.tables[0]


def test_a_table_that_keeps_every_column_in_view_is_caught(monkeypatch):
    drawn = Drawn(monkeypatch)
    monkeypatch.setattr(theme, "PHONE_UNITS", 99)
    theme.phone_table(FRAME, FORMATS)
    with pytest.raises(AssertionError):
        check_a_phone_table_fits(drawn, FRAME)


def words(text: str) -> int:
    """The length of the longest word a column must hold on one line."""
    return max((len(w) for w in re.split(r"[\s\-/]+", str(text))), default=0)


def test_a_column_with_a_long_word_gets_the_room_for_it(monkeypatch):
    """"Grundskyld" in a sixth of a phone was drawn "Grun|dskyl|d", and 10594 as two numbers."""
    drawn = Drawn(monkeypatch)
    frame = pd.DataFrame({"Kommune": ["Frederiksberg"], "Grundskyld": [3.1], "Kommuneskat %": [24.5],
                          "Kirkeskat %": [0.5], "Kr. i alt": [1234567.0], "Ændring": [0.0]})
    theme.phone_table(frame, {"Kr. i alt": "localized"})
    check_a_phone_table_fits(drawn, frame)
    for place, table in enumerate(drawn.tables):
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", table)
        columns = len(drawn.heads(place))
        units = [theme.phone_units(max(words(c) for c in cells[i::columns])) for i in range(1, columns)]
        assert sum(units) <= theme.PHONE_UNITS or columns == 2, (drawn.heads(place), units)


def test_no_table_may_break_inside_a_word():
    """`anywhere` lets a column shrink below its longest word, so the browser cuts words and figures in two."""
    rules = [block for block in theme.CSS.split("}") if re.search(r"\b(th|td)\b|ptable", block.split("{")[0])]
    assert rules, "no table rules found"
    for block in rules:
        assert "anywhere" not in block and "break-all" not in block, block.strip()


def test_every_table_the_pages_draw_goes_through_the_phone_path():
    """A `st.dataframe` in a page scrolls sideways on a phone: only `theme` may call it, behind `device.phone()`."""
    from pathlib import Path
    root = Path(theme.__file__).parent
    for path in sorted(root.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for place in (m.start() for m in re.finditer(r"st\.dataframe\(", text)):
            assert "device.phone()" in text[text.rfind("\ndef ", 0, place):place], f"{path.name}: a table with no phone path"


# --- a chart label at the edge of the figure -----------------------------------------------------------------

def test_the_postcode_bars_leave_room_for_their_labels_on_a_phone(monkeypatch):
    """The longest bar ends at 1/factor of the plot; its label ("62,442 (+23%)", about 100 px) needs the rest.
    A phone's plot is about 190 px wide (320 px screen, 110 px of postcode names)."""
    monkeypatch.setattr(device, "phone", lambda: True)
    assert (1 - 1 / by_postcode.label_room()) * 190 >= 100
    monkeypatch.setattr(device, "phone", lambda: False)
    assert by_postcode.label_room() == 1.5


# --- a colour bar's title under a map: one line of it wider than the screen is cut at both ends --------------------

def long_titles() -> list[tuple[str, str]]:
    out = []
    for language in ("en", "da"):
        with i18n.using(language):
            out.append((language, i18n.t("Stations per 100,000 residents, darkest = this or more")))
            out.append((language, i18n.t("Holiday homes, % of dwellings")))
            out += [(language, i18n.t(finder.MEASURES[key][0])) for key in finder.MEASURES]
    return out


def check_the_titles_fit_a_phone(chars: int, margin_below: int) -> None:
    for language, title in long_titles():
        with i18n.using(language):
            text = theme.legend_bar(title)["title"]["text"]
        lines = text.split("<br>")
        assert max(len(line) for line in lines) <= chars + 0, (language, lines)
        assert margin_below >= 39 + 15 * len(lines), (language, len(lines))


def test_a_colour_bar_title_is_wrapped_to_a_320_px_screen_and_has_room_below_the_map():
    # 36 characters of 12 px type are about 230 px, under the 288 px of a 320 px screen.
    check_the_titles_fit_a_phone(36, theme.MAP_MARGIN["b"])


def test_a_title_in_one_long_line_is_caught(monkeypatch):
    monkeypatch.setattr(theme, "TITLE_CHARS", 200)
    with pytest.raises(AssertionError):
        check_the_titles_fit_a_phone(36, theme.MAP_MARGIN["b"])
    with pytest.raises(AssertionError):
        check_the_titles_fit_a_phone(36, 40)

