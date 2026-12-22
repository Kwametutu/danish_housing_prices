"""What kind of screen the reader has, from the browser's own User-Agent header."""

import streamlit as st


def agent() -> str:
    """The reader's User-Agent, lower case; empty outside a running page (scripts and most tests)."""
    try:
        return (st.context.headers.get("User-Agent") or "").lower()
    except Exception:  # outside a running page there are no headers
        return ""


def map_width() -> int:
    """About how wide a map will be on this reader's screen: a phone, a tablet or a computer."""
    seen = agent()
    if "iphone" in seen or ("android" in seen and "mobile" in seen):
        return 340
    if "ipad" in seen or "tablet" in seen or "android" in seen:
        return 640
    return 700


def map_height(on_phone: int, elsewhere: int) -> int:
    """A map's height: on a phone the screen's width limits the map, elsewhere the map is drawn large."""
    return on_phone if phone() else elsewhere


# Heights of the maps, in px: (on a phone, elsewhere). A choropleth of the country leaves ``theme.MAP_MARGIN``
# (100 px) under it for its colour bar.
COUNTRY_MAP = (460, 700)
AREA_MAP = (600, 720)
RAIL_MAP = (760, 860)
RAIL_AREA_MAP = (640, 720)


def phone() -> bool:
    """True on a phone, where a table is drawn to the screen's width instead of scrolling sideways."""
    return map_width() < 400
