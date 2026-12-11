"""Danish housing prices. One set of filters, shared by every view; reads only data/gold.

The shared filters:

| Control | Question it answers        | Default    | What it changes                  |
|:--------|:---------------------------|:-----------|:---------------------------------|
| Area    | What about my area?        | Copenhagen | every view                       |
| Type    | Houses, flats or cottages? | Houses     | every view                       |
| Compare | Against which other area?  | none       | cards, table, charts and ranking |

Local choices (period, ranking group, sort, measure) sit on the panel they change.
Every choice is kept when the view changes and is written into the address, so a
link reproduces the page.
"""

import sys
from pathlib import Path

# A push updates the running app in place: drop our modules if their files changed.
for _name in ("housing", "market", "views"):
    _module = sys.modules.get(_name)
    if _module and getattr(_module, "_mtime", None) != Path(_module.__file__).stat().st_mtime_ns:
        del sys.modules[_name]

import streamlit as st  # noqa: E402

import housing  # noqa: E402
import market  # noqa: E402
import views  # noqa: E402

for _module in (housing, market, views):
    _module._mtime = Path(_module.__file__).stat().st_mtime_ns

st.set_page_config(page_title="Danish housing prices", page_icon="🏠", layout="wide")
st.html(
    "<style>"
    "[data-testid='stMainBlockContainer'] { max-width: 1080px; padding-top: 3.5rem; }"
    "h1 { font-size: 2rem !important; }"
    "@media (max-width: 640px) {"
    "h1 { font-size: 1.45rem !important; }"
    "[data-testid='stMainBlockContainer'] { padding-left: 1rem; padding-right: 1rem; }"
    "[data-testid='stMarkdownContainer'] table { font-size: 0.8rem; width: 100%; }"
    "[data-testid='stMarkdownContainer'] :is(th, td) { padding: 0.25rem 0.3rem; }"
    "[data-testid='stMetric'] { padding: 0.5rem 0.75rem; }"
    "[data-testid='stMetricValue'] { font-size: 1.35rem; }"
    "}</style>"
)

data = views.load(views.data_version())
DEFAULTS = {"area": "101", "type": "0111", "vs": None, "from": "2004", "sort": "price",
            "measure": "index"}


def reset() -> None:
    for key, value in DEFAULTS.items():
        st.session_state[key] = value
    st.session_state["group"] = views.group_of(data, DEFAULTS["area"])
    st.session_state["_group_follows"] = DEFAULTS["area"]


st.title("Housing prices: Sjælland and Greater Copenhagen")
view = st.segmented_control(
    "View", list(views.VIEWS), format_func=views.VIEWS.get, default="price", required=True,
    key="view", bind="query-params", label_visibility="collapsed",
)

left, middle, right = st.columns([5, 5, 4], vertical_alignment="bottom")
# The type is read first, because the area list marks what has no price for it.
kind = middle.radio(
    "Property type", list(housing.PROPERTY_TYPES), format_func=housing.PROPERTY_TYPES.get,
    horizontal=True, key="type", bind="query-params",
)
area = left.selectbox(
    "Area", data.codes, index=data.codes.index(DEFAULTS["area"]), key="area",
    format_func=lambda code: views.option(data, code, kind), bind="query-params",
    help="Type to search: 46 municipalities, the wider areas and all Denmark.",
)
others = [code for code in data.codes if code not in (area, "000")]
if st.session_state.get("vs") not in (None, *others):
    st.session_state["vs"] = None
with right.container(horizontal=True, vertical_alignment="bottom"):
    chosen_now = st.session_state.get("vs")
    with st.popover(f"vs {data.names[chosen_now]}" if chosen_now in data.names else "Compare"):
        other = st.selectbox(
            "Compare with", others, index=None, key="vs", placeholder="Choose a second area",
            format_func=lambda code: views.option(data, code, kind), bind="query-params",
        )
    st.button("Reset", on_click=reset, help="Back to Copenhagen houses, nothing compared.")

selection = views.Selection(area=area, kind=kind, other=other)
views.DRAW[view](data, selection)
views.footer(data)
