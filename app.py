"""Buying a home in Denmark: prices, areas, costs and the economy. Reads only data/.

The shared filters, and which views show them:

| Control | Question it answers        | Default    | Views                              |
|:--------|:---------------------------|:-----------|:-----------------------------------|
| Area    | What about my area?        | Copenhagen | all but buy, economy and sources   |
| Type    | Houses, flats or cottages? | Houses     | prices, find, afford, economy      |
| Period  | Which year or quarter?     | Latest     | prices, find, profile, afford; years on homes, tax |
| Compare | Against which other areas? | none       | prices, profile, homes, tax        |
| Country | Denmark, or the typical    | Denmark    | the same views                     |
|         | municipality, as the rest  |            |                                    |

Local choices sit on the view they change and are kept when the view changes. The shared
filters, the finder's filters and the loan sliders are written into the address, so a link
reproduces them. The reader's income, the two valuation figures, the map layers and the
checklist ticks are not: they stay in the visit.
"""

import sys
from pathlib import Path

import streamlit as st

import reloads

# A push updates the running app in place: drop our modules if their files changed. Visitors' sessions
# run this at the same moment, so the check, the drop, the imports and the stamps run under one lock
# (see reloads.py); outside it a session could drop modules another is still importing.
_OURS = ("i18n", "housing", "weather", "market", "postcodes", "context", "checks", "rules", "see", "theme",
         "by_postcode", "views", "finder", "area_profile", "climate", "nature", "costs", "taxes",
         "checklist", "outlook", "sources", "homes", "distances", "history", "trends", "transport", "sdg",
         "sdg_progress", "sdg_view", "radar", "circular", "waste", "device", "vital", "social", "places",
         "parishes", "parish_view", "emissions", "emissions_view", "regions")
with reloads.LOCK:
    reloads.drop_if_stale(_OURS)
    # A push writes its files one after another, so one can change while this run imports it. A module
    # keeps the time its file had before the imports, and keeps it: a later time would mark old code as
    # current until the server restarts. (Done here: the server never rereads reloads.py itself.)
    times = {name: Path(__file__).with_name(f"{name}.py").stat().st_mtime_ns for name in _OURS}

    import area_profile  # noqa: E402
    import emissions_view  # noqa: E402
    import parish_view  # noqa: E402
    import regions  # noqa: E402
    import homes  # noqa: E402
    import distances  # noqa: E402
    import trends  # noqa: E402
    import checklist  # noqa: E402
    import circular  # noqa: E402
    import checks  # noqa: E402, F401
    import context  # noqa: E402
    import costs  # noqa: E402
    import finder  # noqa: E402
    import housing  # noqa: E402
    import i18n  # noqa: E402
    import market  # noqa: E402
    import nature  # noqa: E402
    import transport  # noqa: E402
    import outlook  # noqa: E402
    import rules  # noqa: E402, F401
    import sdg_view  # noqa: E402
    import see  # noqa: E402, F401
    import sources  # noqa: E402
    import taxes  # noqa: E402
    import theme  # noqa: E402
    import views  # noqa: E402

    for name in _OURS:
        sys.modules[name].__dict__.setdefault("_mtime", times[name])

i18n.start()
st.set_page_config(page_title=i18n.t("A multidimensional data-based outlook on Danish municipalities | SEE"), page_icon=":material/insights:",
                   layout="wide")
st.html(theme.CSS)

data = views.load(views.data_version())
DEFAULTS = {"area": "101", "type": "0111", "vs": [], "ref": "national"}
def _profile(data, pick) -> None:
    """What the area is like, how it has changed, then how far its postcodes are from day care."""
    area_profile.draw(data, pick)
    emissions_view.draw(data, pick)
    parish_view.draw(data, pick)
    trends.draw(data, pick)
    distances.draw(data, pick)


DRAW = {
    "price": views.price,
    "find": finder.draw,
    "profile": _profile,
    "homes": homes.draw,
    "nature": nature.draw,
    "sdg": sdg_view.draw,
    "circular": circular.draw,
    "transport": transport.draw,
    "afford": costs.draw,
    "tax": taxes.draw,
    "buy": checklist.draw,
    "economy": outlook.draw,
    "sources": sources.draw,
}
FILTERS = {
    "price": ("area", "type", "period", "vs"),
    "find": ("area", "type", "period"),
    "profile": ("area", "period", "vs"),
    "homes": ("area", "period", "vs"),
    "nature": ("area",),
    "sdg": ("area", "vs"),
    "circular": ("period",),
    "transport": ("area",),
    "afford": ("area", "type", "period"),
    "tax": ("area", "period", "vs"),
    "buy": (),
    "economy": (),  # its one property-type choice sits beside the chart it changes (outlook.py)
    "sources": (),
}


def reset() -> None:
    local = {"from": "2004", "measure": "index", "for": "key", "part": "land",
             "scenario": "medium", "ahead": "2041-2070"}
    local["period"] = views.NEWEST
    for key, value in {**DEFAULTS, **local}.items():
        st.session_state[key] = list(value) if isinstance(value, list) else value
    finder.reset()
    costs.reset(data)
    taxes.reset()
    regions.reset()
    st.session_state["layers"] = list(nature.SHOWN_FIRST)
    # Pickers that live in one panel: by prefix, so a new one is not forgotten.
    for key in [k for k in st.session_state if str(k).startswith((trends.SUBJECT, trends.MEASURE, distances.KIND_KEY))]:
        del st.session_state[key]


def open_section() -> None:
    st.session_state["view"] = views.SECTIONS[st.session_state["section"]][2][0]


views.header(data)
# A link may name a page the way it used to be called.
link = st.query_params.get("view", "")
asked = views.view_of(link)
if asked and link != views.VIEWS[asked] and "view" not in st.session_state:
    del st.query_params["view"]
    st.session_state["view"] = asked
st.session_state["section"] = views.section_of(st.session_state.get("view") or asked or "price")
section = st.segmented_control(
    i18n.t("Section"), list(views.SECTIONS), key="section", required=True, on_change=open_section,
    format_func=i18n.held(lambda key: f":material/{views.SECTIONS[key][1]}: {i18n.t(views.SECTIONS[key][0])}"),
    label_visibility="collapsed",
)
view = i18n.choose(
    st.segmented_control, i18n.t("Page"), list(views.VIEWS), names=views.VIEWS.get,
    default=None if "view" in st.session_state else "price", required=True,
    key="view", label_visibility="collapsed",
)
theme.only(views.SECTIONS[section][2], list(views.VIEWS))
st.caption(i18n.t(views.QUESTIONS[view]))

kind, area, others, reference = DEFAULTS["type"], DEFAULTS["area"], [], DEFAULTS["ref"]
period = views.NEWEST
shown = FILTERS[view]
if view == "nature" and nature.shows_weather():  # the one part of that page with a figure for each year
    shown = ("area", "period")
# How wide each filter is in its row, against the others.
WIDTHS = {"area": 6, "type": 6, "period": 3, "vs": 1, "ref": 6}


if shown:
    columns = {}
    for row in views.filter_rows(view, shown):
        widths = [WIDTHS[name] for name in row]
        if row == ["period"]:  # alone in its row it keeps its usual width, not the whole page
            widths = [3, 9]
        columns |= zip(row, st.columns(widths, vertical_alignment="top"))
    if "area" in shown:
        known = {views.option(data, code) for code in data.codes}
        earlier = {views.earlier_option(data, code): code for code in data.codes}
        earlier |= {views.bare_option(data, code): code for code in data.codes}
        asked = st.query_params.get("area")

        def _linked(label: str) -> str | None:
            """The area a link names: by a label of any era, else by the number after its last "·", so a
            renamed municipality (Århus became Aarhus, 22 Dec 2026) keeps the links shared before."""
            if label in earlier:
                return earlier[label]
            code = str(label).rsplit("·", 1)[-1].strip()
            return code if code in data.codes else None

        if "area" not in st.session_state and asked not in known:
            st.query_params.pop("area", None)  # an old link keeps its area; a mistyped one does not
            st.session_state["area"] = _linked(asked) or DEFAULTS["area"]
        placed = views.place_entries(data)

        def _open_place() -> None:
            """A postcode, parish or town was picked from the list: show the municipality it lies in."""
            picked = st.session_state.get("area", "")
            if picked in placed:
                place, kind, _, code = placed[picked]
                st.session_state["area"] = code
                # A parish picked here is the one the parish panel opens with.
                found = data.parishes[(data.parishes["name"] == place) & (data.parishes.area_code == code)]
                if "parish" in kind and len(found):
                    st.session_state["parish"] = st.session_state["parish_picked"] = found.parish.iloc[0]

        area = i18n.choose(
            columns["area"].selectbox, i18n.t("Area"), [*data.codes, *placed], key="area",
            names=lambda code: views.place_label(data, placed[code], False) if code in placed else views.option(data, code),
            shown=lambda code: views.place_label(data, placed[code], True) if code in placed else views.shown_option(data, code),
            persist_state="session", on_change=_open_place,
            help=i18n.t("Type a name, a municipality number, a postcode, a parish or a town to search. The list holds {count} municipalities, the wider areas and all of Denmark, and every postcode, parish and town, which opens the municipality it lies in.",
                        count=len(data.towns)),
        )
        parish_view.note(data, area, view, columns["area"])
    if "type" in shown:
        kind = i18n.choose(
            columns["type"].radio, i18n.t("Property type"), list(housing.TYPE_CHOICES),
            names=housing.TYPE_CHOICES.get, shown=housing.kind_name,
            horizontal=True, key="type", persist_state="session",
        )
    if "period" in columns:
        if "quarter" in st.query_params:  # a link made while the price page had its own quarter box
            asked = st.query_params.pop("quarter")
            if "period" not in st.query_params:
                st.session_state.setdefault("period", asked)
        period = views.period_control(data, view, columns["period"])
    if "vs" in shown:
        options = [code for code in data.codes if code not in (area, "000")]
        asked = st.query_params.get_all("vs")
        if "vs" not in st.session_state and any(a not in known for a in asked):
            # An old link names the area its own way, or holds one area where there are now up to three.
            st.query_params.pop("vs", None)
            st.session_state["vs"] = [c for c in map(_linked, asked) if c][: theme.MAX_COMPARED]
        held = st.session_state.get("vs")
        held = [] if held is None else [held] if isinstance(held, str) else list(held)
        if "vs" in st.session_state:
            st.session_state["vs"] = [c for c in held if c in options][: theme.MAX_COMPARED]
        others = i18n.choose(
            columns["vs"].multiselect, i18n.t("Compare with"), options, key="vs", default=[],
            placeholder=i18n.t("No other area"), names=lambda code: views.option(data, code),
            shown=lambda code: views.shown_option(data, code), persist_state="session",
            max_selections=theme.MAX_COMPARED,
            help=i18n.t("Up to {count} areas, drawn beside the one you chose.", count=theme.MAX_COMPARED),
        )
        reference = i18n.choose(
            columns["ref"].segmented_control, i18n.t("Rest of the country shown as"), list(views.REFERENCES),
            names=views.REFERENCES.get, default=None if "ref" in st.session_state else "national",
            key="ref", required=True, persist_state="session",
        )

yearly = view in views.YEARLY  # those pages read their own year from the period
if period != views.NEWEST and yearly:
    st.caption(i18n.t(views.YEARLY[view][1], year=period))
elif period != views.NEWEST:
    st.caption(i18n.t("Showing {period}. Prices are those of that time; other figures show the newest year up to "
                      "then, or their newest where there is no yearly series.", period=views.period_name(period)))
DRAW[view](data if yearly else views.at_period(data, period),
           views.Selection(area=area, kind=kind, others=tuple(others), reference=reference, period=period))
if shown:
    st.button(i18n.t("Reset all choices"), on_click=reset,
              help=i18n.t("Back to Copenhagen houses, no filters and the starting figures."))
views.footer(data)
