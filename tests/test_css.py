"""Every class the pages write into their markup has a style rule: a rule lost in an edit shows only on screen."""

import re
from pathlib import Path

import plotly.graph_objects as go

import theme

ROOT = Path(theme.__file__).parent
# Classes that are hooks for the tests or the browser, not looks.
NO_STYLE = {"columns", "head", "motto", "kicker", "chips", "sides", "fill", "fit", "icon", "sr-only"}


def test_every_class_in_the_markup_has_a_rule():
    used = set()
    for path in ROOT.glob("*.py"):
        if path.name in ("pipeline.py", "extract.py"):
            continue
        for match in re.finditer(r"""class=\\?["']([A-Za-z][\w -]*)\\?["']""", path.read_text()):
            used |= set(match.group(1).split())
    missing = sorted(c for c in used if f".{c}" not in theme.CSS and c not in NO_STYLE)
    assert not missing, f"classes with no style rule in theme.CSS: {missing}"


def test_the_planted_fault_is_caught(monkeypatch):
    """The check has to fail when a rule is taken out (the profile tiles lost theirs on 12 December 2026)."""
    monkeypatch.setattr(theme, "CSS", theme.CSS.replace(".tiles {", ".gone {"))
    try:
        test_every_class_in_the_markup_has_a_rule()
    except AssertionError as error:
        assert "tiles" in str(error)
    else:
        raise AssertionError("a lost rule was not noticed")


def _contrast(foreground: str, background: tuple[int, int, int]) -> float:
    def light(rgb):
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in rgb)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    mine = light(tuple(int(foreground[i:i + 2], 16) for i in (1, 3, 5)))
    other = light(background)
    return (max(mine, other) + 0.05) / (min(mine, other) + 0.05)


def test_the_chosen_segment_text_reads_at_4_5_to_1_in_both_themes():
    """The primary colour that gives the chip white text (4.6:1) is only 3.89:1 as text on the dark page, so the
    chosen language, the chosen segments and the chosen pills take their own text colour (measured live on 17 December 2026: dark page
    rgb(23, 22, 20))."""
    rule = re.search(r"""button\[data-variant\]\[aria-checked=['"]?true['"]?\] p,\s*"""
                     r"""button\[data-variant='pills'\]\[aria-pressed='true'\] p,\s*"""  # a chosen pill, too
                     r"""\[data-testid='stSliderThumbValue'\] p\s*\{[^}]*"""
                     r"""color:\s*light-dark\((#\w{6}),\s*(#\w{6})\)""", theme.CSS)
    assert rule, "no text colour for the chosen segment"
    assert _contrast(rule.group(1), (255, 255, 255)) >= 4.5 and _contrast(rule.group(2), (23, 22, 20)) >= 4.5
    assert _contrast("#3574cc", (23, 22, 20)) < 4.5, "the primary colour alone fails, which is why the rule exists"


def test_no_text_is_under_11_px_at_phone_width():
    """The header chips were 0.66rem (10.56 px) on a phone."""
    phone = theme.CSS[theme.CSS.index("@media (max-width: 640px)"):theme.CSS.index("@media (max-width: 360px)")]
    sizes = [float(n) * 16 for n in re.findall(r"font-size:\s*(\d*\.?\d+)rem", phone)]
    assert sizes and min(sizes) >= 11, sorted(sizes)[:3]


def test_the_typeface_is_served_by_the_app_with_its_licence():
    """Inter is served from static/fonts (no request to another server); a missing file would fall back silently."""
    import tomllib
    config = tomllib.loads((ROOT / ".streamlit/config.toml").read_text())
    assert config["server"]["enableStaticServing"] is True
    faces = config["theme"]["fontFaces"]
    assert {f["style"] for f in faces} == {"normal", "italic"}
    for face in faces:
        assert face["url"].startswith("app/static/") and (ROOT / face["url"].removeprefix("app/")).stat().st_size > 100_000
    assert "SIL Open Font License" in (ROOT / "static/fonts/inter_license.txt").read_text()
    assert config["theme"]["font"].startswith(faces[0]["family"])
    figure = go.Figure()
    theme.figures(figure)
    assert figure.layout.font.family == theme.FONT


def test_the_area_box_keeps_room_for_the_longest_name():
    """At 768 and 960 px the area name was cut ("Copenhagen (Greater Copenhagen) ·", the number lost); the column
    now has a minimum width that holds the longest name (scripts/device_audit.py measures it: "value-cut")."""
    css = (ROOT / "theme.py").read_text()
    assert "[data-testid='stColumn']:has(.st-key-area) { min-width: min(100%, 23.5rem); }" in css
    assert "[data-testid='stSelectbox'] input { text-overflow: ellipsis; }" in css


def test_the_header_chips_wrap_instead_of_widening_the_page():
    """With ``flex: none`` the chips kept their one-line width and pushed the page 7 px sideways in Danish at 768 px."""
    css = (ROOT / "theme.py").read_text()
    assert ".hero.compact .chips { margin-top: 0; flex: 0 1 auto; max-width: 100%; }" in css


def test_a_button_with_help_text_keeps_its_size_on_a_tablet():
    """Only the help icon grows to a 44 px target: the rule once padded every button inside a tooltip target, and Reset all
    choices stood 74 px tall in its 46 px slot at 1024 px and narrower."""
    css = (ROOT / "theme.py").read_text()
    assert "[data-testid='stTooltipHoverTarget'] button:not([data-testid^='stBaseButton'])" in css
    assert "[data-testid='stTooltipHoverTarget'] button { box-sizing" not in css
