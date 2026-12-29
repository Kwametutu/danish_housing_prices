"""The page in English or Danish: one place for every word and number a reader sees.

The English text is the key. ``locales/da.json`` maps each English text to its Danish one,
and ``t`` picks the reader's language. A sentence with figures in it is one template with
named places (``t("{count} of {total} match", count=3, total=98)``), never pieces glued
together, so that Danish can put the words in its own order.

The language comes from the ``lang`` query parameter (``en`` when absent), is kept in the
session and written back to the address. Every other choice in the address keeps its
English value in both languages, so that a shared link opens the same page in either
(``choose``).

Numbers follow the language: 1,234.5 and 30% in English, 1.234,5 and 30 % in Danish. A
whole number stays whole in both (30, never 30.0 or 30,0); that is the callers' rule.
"""

from __future__ import annotations

import datetime as dt
import json
import numbers
import re
import string
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

DEFAULT = "en"
# Language code -> its name on the switch.
LANGUAGES = {"en": "EN", "da": "DA"}
KEY = "lang"  # the query parameter and the session key
SWITCH = "lang_switch"  # the switch's widget key
LOCALES = Path(__file__).resolve().parent / "locales"
TRANSLATIONS: dict[str, dict[str, str]] = {
    code: json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    for code in LANGUAGES if code != DEFAULT
}
# A text the page asked for that has no translation: the tests require this to stay empty.
MISSING: set[str] = set()
# Separates a context from the text in a key, for a word that needs two translations
# (not "|", which the markdown tables use).
CONTEXT = "::"

MONTHS = {"da": ("januar", "februar", "marts", "april", "maj", "juni", "juli", "august",
                 "september", "oktober", "november", "december")}

_forced = threading.local()  # the language ``using`` sets, per thread


def mark(text: str, ctx: str | None = None) -> str:
    """Mark a text kept in a table for translation where it is shown; returns it unchanged.

    The tests read every ``mark`` and ``t`` call, so a text in a table still has to have its
    Danish entry. ``ctx`` is given when the same English word is translated two ways.
    """
    return text


def lang() -> str:
    """The reader's language: ``en`` outside a running page (scripts and most tests)."""
    forced = getattr(_forced, "language", None)
    if forced is not None:
        return forced
    from streamlit.runtime.scriptrunner import get_script_run_ctx

    if get_script_run_ctx(suppress_warning=True) is None:
        return DEFAULT
    import streamlit as st

    chosen = st.session_state.get(KEY, DEFAULT)
    return chosen if chosen in LANGUAGES else DEFAULT


@contextmanager
def using(language: str) -> Iterator[None]:
    """Work in ``language`` for a while, whatever the session says (for tests)."""
    before = getattr(_forced, "language", None)
    _forced.language = language
    try:
        yield
    finally:
        _forced.language = before


def held(show: Callable[[Any], str]) -> Callable[[Any], str]:
    """``show`` fixed to the language of this run, for a widget's ``format_func``.

    Streamlit can call a format function outside the run that drew the widget (the test
    harness does), where the session's language is not known.
    """
    language = lang()

    def shown(option: Any) -> str:
        with using(language):
            return show(option)

    return shown


def key_of(text: str, ctx: str | None = None) -> str:
    """The key of a text in the locale files."""
    return text if ctx is None else f"{ctx}{CONTEXT}{text}"


def english_of(key: str) -> str:
    """The English text of a key, without its context."""
    return key.split(CONTEXT, 1)[-1]


# A figure whose decimals are all zero ("16,822.0", "+5.00"), not one inside a version number ("v5.13.0").
_WHOLE = re.compile(r"(?<![\d.,\w])([+\-−]?\d[\d,]*)\.0+(?![\d.])")


def whole(text: str) -> str:
    """Whole numbers written whole: "7.0 µg/m³" is "7 µg/m³" and "41.0%" is "41%"; 6.9 keeps its decimal."""
    return _WHOLE.sub(r"\1", text)


def localise(text: str) -> str:
    """A number formatted the English way (1,234.5 and 30%), written in the reader's language, whole numbers whole."""
    text = whole(text)
    if lang() == DEFAULT:
        return text
    swapped = text.translate(str.maketrans({",": ".", ".": ","}))
    return re.sub(r"(?<=\d)%", " %", swapped)


class _Formatter(string.Formatter):
    """``str.format``, with every number in a template written in the reader's language."""

    def format_field(self, value: Any, format_spec: str) -> str:
        text = format(value, format_spec)
        if isinstance(value, numbers.Real) and not isinstance(value, bool):
            return localise(text)
        return text


_FORMATTER = _Formatter()


def t(text: str, ctx: str | None = None, **values: Any) -> str:
    """``text`` in the reader's language, with ``values`` put in its named places.

    Parameters
    ----------
    text : str
        The English text, which is also the key. Written as a literal at the call, or kept in a
        table with ``mark``, so that the tests can find it.
    ctx : str, optional
        A context, for an English word that is translated two ways.
    **values
        The figures and names for the template's places. Numbers given raw are formatted by
        the place's format and written in the reader's language.

    Returns
    -------
    str
        The text to show. A missing translation falls back to English and is recorded in
        ``MISSING``, which the tests require to stay empty.
    """
    language = lang()
    if language != DEFAULT:
        key = key_of(text, ctx)
        found = TRANSLATIONS[language].get(key)
        if found is None:
            MISSING.add(key)
        else:
            text = found
    return _FORMATTER.format(text, **values) if values else text


def percent_gap() -> str:
    """What stands between a figure and a following % sign: nothing in English, a space in Danish."""
    return "" if lang() == DEFAULT else " "


def number(value: float, decimals: int = 0) -> str:
    """A figure with thousands grouped: 1,234.5 in English, 1.234,5 in Danish."""
    return localise(f"{value:,.{decimals}f}")


def day(when: str | dt.date) -> str:
    """A date (ISO, or written "18 September 2026"): "18. september 2026" in Danish."""
    if isinstance(when, str):
        written = re.fullmatch(r"\d{1,2} [A-Z][a-z]+ \d{4}", when)
        date = dt.datetime.strptime(when, "%d %B %Y").date() if written else dt.date.fromisoformat(when[:10])
    else:
        date = when
    if lang() == DEFAULT:
        return f"{date.day} {date:%B %Y}"
    return f"{date.day}. {MONTHS[lang()][date.month - 1]} {date.year}"


def month(when: dt.date) -> str:
    """A month: "September 2026" in English, "september 2026" in Danish."""
    if lang() == DEFAULT:
        return f"{when:%B %Y}"
    return f"{MONTHS[lang()][when.month - 1]} {when.year}"


def quarter(year: int, number_in_year: int) -> str:
    """A quarter: "2026 Q2" in English, "2. kvt. 2026" in Danish."""
    if lang() == DEFAULT:
        return f"{year} Q{number_in_year}"
    return f"{number_in_year}. kvt. {year}"


def quarter_format() -> str:
    """How a chart's hover writes a quarter, in Plotly's date format."""
    return "%Y Q%q" if lang() == DEFAULT else "%q. kvt. %Y"


def _month(year: int, month: int) -> str:
    """A month by name: November 2025, november 2025 in Danish."""
    name = dt.date(year, month, 1).strftime("%B") if lang() == DEFAULT else MONTHS[lang()][month - 1]
    return f"{name} {year}"


def period(text: str) -> str:
    """A period as the data write it ("2025 Q4 to 2026 Q3", "2025-11 to 2026-10", "draft 2026"), as a reader
    would write it, in the reader's language."""
    if not text:
        return text
    text = re.sub(r"\b(\d{4})-(0[1-9]|1[0-2])\b", lambda m: _month(int(m[1]), int(m[2])), text)
    if lang() == DEFAULT:
        return text
    text = re.sub(r"(\d{4}) Q(\d)", lambda m: quarter(int(m[1]), int(m[2])), text)
    return text.replace(" to ", t(" to ")).replace("draft ", t("draft "))


def translated(text: str) -> str:
    """``text`` in the reader's language if it has a translation, else as it is.

    For names that are partly proper names: the municipalities keep their own names, the
    wider areas (marked in ``housing``) are translated.
    """
    if lang() == DEFAULT:
        return text
    return TRANSLATIONS[lang()].get(text, text)


class Names(dict):
    """Area code -> name, read in the reader's language.

    A municipality keeps its name; a wider area ("All Denmark") is translated. ``english``
    gives the name as the data hold it, which the address uses.
    """

    def __getitem__(self, code: str) -> str:
        return translated(super().__getitem__(code))

    def english(self, code: str) -> str:
        return super().__getitem__(code)


def choose(widget: Callable, label: str, options: Sequence, *, key: str,
           names: Callable[[Any], str], shown: Callable[[Any], str] | None = None,
           **kwargs: Any) -> Any:
    """Draw a choice whose value is kept in the address by its English name, in any language.

    Parameters
    ----------
    widget : callable
        ``st.radio``, ``st.selectbox``, ``st.segmented_control`` or ``st.pills``, or the same
        on a column.
    label : str
        The label, already in the reader's language.
    options : sequence
        The options.
    key : str
        The widget key, which is also the query parameter.
    names : callable
        Option -> its English name: what the address holds and the key of its translation.
    shown : callable, optional
        Option -> what the reader sees, when that is not simply ``t(names(option))``.
    **kwargs
        Everything else the widget takes, as in English.

    In English Streamlit keeps the choice in the address (``bind``), as it always has. In
    Danish the names shown differ from those in the address, so the widget is not bound: the
    English name is read from the address here and written back after the widget.
    """
    options = list(options)
    start_name = "index" if widget.__name__ in ("radio", "selectbox") else "default"
    if start_name == "index":
        index = kwargs.get("index", 0)
        start = None if index is None else options[index]
    else:
        start = kwargs.get("default")
    if lang() == DEFAULT:
        return widget(label, options, key=key, format_func=names, bind="query-params", **kwargs)

    import streamlit as st

    # the address then holds the key once for each choice
    many = widget.__name__ == "multiselect" or kwargs.get("selection_mode") == "multi"
    asked = st.query_params.get_all(key)
    if key not in st.session_state and asked:
        by_name = {names(option): option for option in options}
        found = [by_name[name] for name in (asked if many else asked[-1:]) if name in by_name]
        if found:
            kwargs[start_name] = found if many else options.index(found[0]) if start_name == "index" else found[0]
    value = widget(label, options, key=key, format_func=held(shown or (lambda o: t(names(o)))), **kwargs)
    if value is None or value == start or (many and not value):
        st.query_params.pop(key, None)
    else:
        st.query_params[key] = [names(v) for v in value] if many else names(value)
    return value


def _switched() -> None:
    """The reader changed language: keep every choice, though the words shown for it change."""
    import streamlit as st

    st.session_state[KEY] = st.session_state[SWITCH]
    # A choice is held by the words the reader saw; set again, it is held by its value.
    for name in list(st.session_state):
        if name in (KEY, SWITCH):
            continue
        try:
            st.session_state[name] = st.session_state[name]
        except Exception:  # buttons and downloads cannot be set, and need not be
            pass


def start() -> None:
    """Read the language once per visit, and keep it in the address."""
    import streamlit as st

    if KEY not in st.session_state:
        asked = st.query_params.get(KEY)
        st.session_state[KEY] = asked if asked in LANGUAGES else DEFAULT
    if st.session_state[KEY] == DEFAULT:
        st.query_params.pop(KEY, None)
    else:
        st.query_params[KEY] = st.session_state[KEY]


def switch() -> None:
    """The EN | DA switch, at the top right of the page."""
    import streamlit as st

    with st.container(horizontal=True, horizontal_alignment="right", key="language"):
        st.segmented_control(
            t("Language"), list(LANGUAGES), format_func=LANGUAGES.get, key=SWITCH,
            default=lang(), required=True, on_change=_switched, label_visibility="collapsed",
        )
