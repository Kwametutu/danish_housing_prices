"""Every class the pages write into their markup has a style rule: a rule lost in an edit shows only on screen."""

import re
from pathlib import Path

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
