"""The look of the page: colours, the banner, cards and the "where it stands" strip.

Series colours are validated for colour-blind readers in both themes. Colour follows
the thing: blue is always the chosen area, orange the compared one, grey the country.
"""

import html

import plotly.graph_objects as go
import streamlit as st

LIGHT = {"area": "#257de0", "other": "#f47230", "third": "#00b894", "grey": "#898781",
         "ink": "#191919", "land": "#e9e8e4", "line": "#ffffff",
         "ramp": ["#dcebfb", "#a9ccf2", "#6fa8e8", "#3d84d8", "#2263b5", "#123f78"]}
DARK = {"area": "#338ced", "other": "#e76624", "third": "#00a888", "grey": "#9c9c9c",
        "ink": "#efefef", "land": "#33353b", "line": "#0e1117",
        "ramp": ["#1d3354", "#244a7c", "#2f68ab", "#468bd8", "#7db3ee", "#c3dcf8"]}
# One accent per subject, used on card edges and section headings.
ACCENTS = {"money": "#257de0", "homes": "#0e93a8", "people": "#7a5ce6", "daily": "#f47230",
           "nature": "#1f9d55", "energy": "#c28100", "climate": "#d6455d"}
# Names of Material Symbols, the line icons Streamlit ships. No emojis anywhere.
ICONS = {"money": "payments", "homes": "home_work", "people": "group", "daily": "commute",
         "nature": "park", "energy": "bolt", "climate": "partly_cloudy_day"}


def colours() -> dict:
    try:
        dark = st.context.theme.type == "dark"
    except AttributeError:
        dark = False
    return DARK if dark else LIGHT


CSS = """<style>
[data-testid='stMainBlockContainer'] { max-width: 1120px; padding-top: 3.2rem; }
.hero { background-color: #0b2f5c;
  background-image: linear-gradient(115deg, #0b2f5c 0%, #14578f 52%, #0f6f60 100%);
  color: #fff; border-radius: 16px; padding: 1.15rem 1.4rem 1.2rem; margin-bottom: .3rem; }
.hero h1 { color: #fff !important; font-size: 1.9rem !important; line-height: 1.2; margin: 0; padding: 0; }
.hero p { color: #e4f0fa; margin: .35rem 0 0; font-size: .98rem; }
.section { display: flex; align-items: center; gap: .55rem; margin: 1.1rem 0 .1rem;
  font-size: 1.15rem; font-weight: 650; border-left: 5px solid var(--accent); padding-left: .6rem; }
.section .icon { font-family: 'Material Symbols Rounded'; font-weight: 400; font-size: 1.35rem;
  line-height: 1; color: var(--accent); white-space: nowrap; flex: none; }
/* A row of cards shares one height; two by two on a phone. */
[class*='st-key-cards'] { display: grid !important; gap: .75rem;
  grid-template-columns: repeat(4, minmax(0, 1fr)); }
[class*='st-key-cards'] > div { width: 100% !important; height: 100%; }
[class*='st-key-cards'] [data-testid='stMetric'] { height: 100%; border-top: 4px solid #257de0;
  background: linear-gradient(180deg, rgba(37,125,224,.09), rgba(37,125,224,0) 70%); }
[class*='st-key-cards'] > div:nth-child(2) [data-testid='stMetric'] { border-top-color: #12806f;
  background: linear-gradient(180deg, rgba(18,128,111,.10), rgba(18,128,111,0) 70%); }
[class*='st-key-cards'] > div:nth-child(3) [data-testid='stMetric'] { border-top-color: #7a5ce6;
  background: linear-gradient(180deg, rgba(122,92,230,.10), rgba(122,92,230,0) 70%); }
[class*='st-key-cards'] > div:nth-child(4) [data-testid='stMetric'] { border-top-color: #f47230;
  background: linear-gradient(180deg, rgba(244,114,48,.10), rgba(244,114,48,0) 70%); }
/* A card's words wrap; nothing is cut off with an ellipsis. */
[data-testid='stMetricLabel'], [data-testid='stMetricLabel'] *,
[data-testid='stMetricValue'], [data-testid='stMetricValue'] *,
[data-testid='stMetricDelta'], [data-testid='stMetricDelta'] * {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
[data-testid='stMetricValue'] { font-size: 1.75rem; line-height: 1.3; }
.tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .75rem; margin: .5rem 0; }
.tile { border: 1px solid rgba(128,128,128,.28); border-radius: 12px; padding: .7rem .85rem .6rem;
  border-top: 4px solid var(--accent); }
.tile .name { font-size: .86rem; opacity: .82; }
.tile .value { font-size: 1.55rem; font-weight: 700; line-height: 1.25; }
.tile .unit { font-size: .8rem; font-weight: 400; opacity: .75; margin-left: .3rem; }
.tile .note { font-size: .78rem; opacity: .75; margin-top: .15rem; }
.strip { position: relative; height: 22px; margin: .45rem 0 .1rem; }
.strip .track { position: absolute; left: 0; right: 0; top: 10px; height: 3px; border-radius: 2px;
  background: rgba(128,128,128,.28); }
.strip i { position: absolute; top: 7px; width: 2px; height: 9px; margin-left: -1px;
  background: rgba(128,128,128,.55); }
.strip b { position: absolute; top: 4px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%;
  box-shadow: 0 0 0 2px var(--background, #fff); }
.strip .dk { position: absolute; top: 2px; width: 3px; height: 19px; margin-left: -1.5px;
  background: currentColor; opacity: .8; }
.ends { display: flex; justify-content: space-between; font-size: .72rem; opacity: .65; }
.key { display: flex; flex-wrap: wrap; gap: 1rem; font-size: .84rem; margin: .3rem 0; align-items: center; }
.key span::before { content: ''; display: inline-block; width: .75rem; height: .75rem;
  border-radius: 50%; margin-right: .35rem; background: var(--dot); vertical-align: -1px; }
.key span.bar::before { width: 3px; border-radius: 0; background: currentColor; }
/* Nine views fit one row on a wide screen when the buttons are a little tighter. */
@media (min-width: 901px) {
  .st-key-view [data-testid='stButtonGroup'] button { padding-left: .5rem; padding-right: .5rem; }
  .st-key-view [data-testid='stButtonGroup'] button * { font-size: .82rem; }
}
/* Four cards in a row need a wide screen; a tablet gets two. */
@media (max-width: 900px) {
  .st-key-view [data-testid='stButtonGroup'] > div { display: grid !important; gap: 5px;
    grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .st-key-view [data-testid='stButtonGroup'] button { width: 100%; height: 100%; margin: 0 !important;
    border-radius: 9px !important; padding: .35rem .2rem; justify-content: center;
    border-right-width: 1px !important; border-right-style: solid !important; }
  .st-key-view [data-testid='stButtonGroup'] button * { white-space: normal !important;
    text-align: center; line-height: 1.25; font-size: .78rem; overflow: visible !important; }
  [class*='st-key-cards'] { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .6rem; }
}
@media (max-width: 640px) {
  .st-key-view [data-testid='stButtonGroup'] > div { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  [data-testid='stMainBlockContainer'] { padding-left: 1rem; padding-right: 1rem; }
  .hero { padding: .85rem 1rem; border-radius: 12px; }
  .hero h1 { font-size: 1.3rem !important; }
  .hero p { font-size: .85rem; }
  [class*='st-key-cards'] { gap: .5rem; }
  [data-testid='stMetric'] { padding: .5rem .7rem; }
  [data-testid='stMetricValue'] { font-size: 1.3rem; }
  .tiles { grid-template-columns: 1fr; }
  [data-testid='stMarkdownContainer'] table { font-size: .8rem; width: 100%; }
  [data-testid='stMarkdownContainer'] :is(th, td) { padding: .25rem .3rem; }
}
</style>"""


def hero(title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>',
        unsafe_allow_html=True,
    )


def section(title: str, domain: str = "money", icon: str = "") -> None:
    st.markdown(
        f'<div class="section" style="--accent:{ACCENTS[domain]}">'
        f'<span class="icon" aria-hidden="true">{icon or ICONS[domain]}</span>'
        f"<span>{html.escape(title)}</span></div>",
        unsafe_allow_html=True,
    )


def position(value: float, low: float, high: float) -> float:
    """Where ``value`` sits between ``low`` and ``high``, in per cent, kept on the track."""
    if high <= low:
        return 50.0
    return round(min(max((value - low) / (high - low), 0), 1) * 100, 2)


def strip(everyone: list[float], marks: list[tuple[float, str]], country: float | None,
          low_text: str, high_text: str) -> str:
    """Every municipality as a tick, the chosen ones as dots, the country as a bar."""
    low, high = min(everyone), max(everyone)
    ticks = "".join(f'<i style="left:{position(v, low, high)}%"></i>' for v in everyone)
    bar = "" if country is None else f'<span class="dk" style="left:{position(country, low, high)}%"></span>'
    dots = "".join(
        f'<b style="left:{position(v, low, high)}%;background:{colour}"></b>'
        for v, colour in reversed(marks)
    )
    return (
        f'<div class="strip"><div class="track"></div>{ticks}{bar}{dots}</div>'
        f'<div class="ends"><span>{low_text}</span><span>{high_text}</span></div>'
    )


def plot(figure: go.Figure, height: int, **layout) -> None:
    """Draw a chart with the page's spacing; no toolbar, and no zooming by accident."""
    figure.update_layout(
        height=height,
        margin={"l": 0, "r": 0, "t": 8, "b": 0},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
        **layout,
    )
    figure.update_xaxes(fixedrange=True)
    figure.update_yaxes(fixedrange=True)
    st.plotly_chart(figure, config={"displayModeBar": False})
