"""The radar of goal scores, drawn as one vector picture with the official goal icons at the spokes.

A chart library places a label by pixels, so an icon beside its spoke would drift as the screen
narrows. Here everything shares one set of coordinates, and the picture scales as a whole: the
icons stay at their spokes, stay sharp, and no empty band opens above or below the circle.

The geometry is in the picture's own units. A phone gets larger icons and type in those units,
because the whole picture is shrunk more to fit it.
"""

import base64
import html
import math
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

ICONS = Path(__file__).resolve().parent / "assets" / "sdg"


class Size(NamedTuple):
    radius: int  # of the circle that stands for 100
    icon: int  # side of a goal icon
    gap: int  # clear space between the circle and an icon
    text: int  # the figures on the scale
    widest: int  # the picture is never shown wider than this many pixels


DESKTOP = Size(radius=216, icon=100, gap=8, text=15, widest=720)
PHONE = Size(radius=132, icon=102, gap=6, text=21, widest=480)


class Series(NamedTuple):
    name: str
    colour: str
    dash: str  # a Plotly line style, as the other charts name them
    values: Sequence[float | None]  # one per spoke


class Spoke(NamedTuple):
    goal: int
    name: str
    note: str  # what hovering the icon says


# Every style theme.COMPARED and area_profile.compared_lines hand out; a missing one stopped the page.
DASHES = {"solid": "", "dash": "9 6", "dot": "2.5 5", "dashdot": "9 5 2.5 5", "longdash": "18 6",
          "longdashdot": "18 5 2.5 5"}
MARKERS = ("circle", "square", "diamond", "triangle", "cross")
FILL = 0.16  # how much of a shape's colour shows inside it


@lru_cache(maxsize=64)
def icon_uri(goal: int, language: str) -> str:
    """The official icon of one goal in the reader's language, ready to embed."""
    data = (ICONS / language / f"{goal}.svg").read_bytes()
    return "data:image/svg+xml;base64," + base64.b64encode(data).decode()


def _turn(place: int, count: float) -> tuple[float, float]:
    """The direction of the ``place``-th spoke, clockwise from twelve o'clock."""
    angle = 2 * math.pi * place / count
    return math.sin(angle), -math.cos(angle)


def icon_centres(count: int, size: Size) -> list[tuple[float, float]]:
    """Where each icon's middle stands, around a circle centred on (0, 0).

    A square has to stand further out on a diagonal than straight above, so each one is moved out
    until the whole of it clears the circle by the gap. With many goals the whole ring moves out
    further, until no icon touches the next one.
    """
    extra = 0
    while True:
        centres = []
        for place in range(count):
            x, y = _turn(place, count)
            out = size.radius + size.gap + extra + size.icon / 2 * (abs(x) + abs(y))
            centres.append((x * out, y * out))
        if all(max(abs(a[0] - b[0]), abs(a[1] - b[1])) >= size.icon + 2
               for a, b in zip(centres, centres[1:] + centres[:1])):
            return centres
        extra += 2


def frame(count: int, size: Size) -> tuple[float, float, float, float]:
    """Left, top, width and height of the smallest box that holds the circle and every icon."""
    half = size.icon / 2
    centres = icon_centres(count, size)
    left = min([-size.radius, *(x - half for x, _ in centres)]) - 1
    right = max([size.radius, *(x + half for x, _ in centres)]) + 1
    top = min([-size.radius, *(y - half for _, y in centres)]) - 1
    bottom = max([size.radius, *(y + half for _, y in centres)]) + 1
    return left, top, right - left, bottom - top


def _marker(kind: str, x: float, y: float, r: float) -> str:
    if kind == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}"/>'
    if kind == "square":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r}" height="{2 * r}"/>'
    shapes = {
        "diamond": ((0, -1.3), (1.3, 0), (0, 1.3), (-1.3, 0)),
        "triangle": ((0, -1.3), (1.2, 0.9), (-1.2, 0.9)),
        "cross": ((-.4, -1.2), (.4, -1.2), (.4, -.4), (1.2, -.4), (1.2, .4), (.4, .4), (.4, 1.2), (-.4, 1.2),
                  (-.4, .4), (-1.2, .4), (-1.2, -.4), (-.4, -.4)),
    }
    points = " ".join(f"{x + a * r:.1f},{y + b * r:.1f}" for a, b in shapes[kind])
    return f'<polygon points="{points}"/>'


def _shape(series: Series, place: int, size: Size) -> list[tuple[int, float, float, float]]:
    """(spoke, value, x, y) for every spoke that has a figure."""
    points = []
    for spoke, value in enumerate(series.values):
        if value is None:
            continue
        x, y = _turn(spoke, len(series.values))
        r = size.radius * value / 100
        points.append((spoke, value, x * r, y * r))
    return points


def _path(points: list[tuple[int, float, float, float]], count: int) -> str:
    """The outline: broken where a goal has no figure, never drawn across the gap."""
    have = {spoke: (x, y) for spoke, _, x, y in points}
    if len(have) == count:
        return "M" + " L".join(f"{have[k][0]:.1f},{have[k][1]:.1f}" for k in range(count)) + " Z"
    path = ""
    for k in range(count):  # one segment for each pair of neighbours that both have a figure
        a, b = have.get(k), have.get((k + 1) % count)
        if a and b:
            path += f"M{a[0]:.1f},{a[1]:.1f} L{b[0]:.1f},{b[1]:.1f} "
    return path.strip()


def _legend(series: Sequence[Series]) -> str:
    items = []
    for place, one in enumerate(series):
        items.append(
            '<span style="display:inline-flex;align-items:center;gap:6px">'
            f'<svg width="34" height="12" viewBox="0 0 34 12" aria-hidden="true">'
            f'<path d="M0 6H34" stroke="{one.colour}" stroke-width="2.8" stroke-dasharray="{DASHES[one.dash]}"/>'
            f'<g fill="{one.colour}">{_marker(MARKERS[place % len(MARKERS)], 17, 6, 4)}</g></svg>'
            f"{html.escape(one.name)}</span>")
    return ('<div style="display:flex;flex-wrap:wrap;justify-content:center;gap:2px 18px;'
            f'font-size:14px;margin-bottom:6px">{"".join(items)}</div>')


def markup(spokes: Sequence[Spoke], series: Sequence[Series], *, language: str, size: Size, label: str,
           paper: str, value_text) -> str:
    """The legend and the picture as HTML.

    ``paper`` is the page's background colour, drawn behind the figures on the scale so that a
    line never runs through them. ``value_text(spoke, series, value)`` says what hovering a
    point shows.
    """
    count = len(spokes)
    left, top, width, height = frame(count, size)
    grid = 'fill="none" stroke="rgba(128,128,128,0.35)" stroke-width="1"'
    out = [f'<svg viewBox="{left:.1f} {top:.1f} {width:.1f} {height:.1f}" role="img" '
           f'aria-label="{html.escape(label)}" style="display:block;width:100%;max-width:{size.widest}px;'
           'height:auto;margin:0 auto 1rem">']   # Streamlit pulls a markdown block up by 1rem; without this the bottom icons overhang it
    out += [f'<circle r="{size.radius * share / 100:.1f}" {grid}/>' for share in (25, 50, 75, 100)]
    for place in range(count):
        x, y = _turn(place, count)
        out.append(f'<path d="M0,0 L{x * size.radius:.1f},{y * size.radius:.1f}" {grid}/>')
    for place, one in enumerate(series):
        points = _shape(one, place, size)
        if not points:
            continue
        area = "M" + " L".join(f"{x:.1f},{y:.1f}" for _, _, x, y in points) + " Z"
        out.append(f'<path d="{area}" fill="{one.colour}" fill-opacity="{FILL}" stroke="none"/>')
        out.append(f'<path d="{_path(points, count)}" fill="none" stroke="{one.colour}" stroke-width="2.8" '
                   f'stroke-linejoin="round" stroke-dasharray="{DASHES[one.dash]}"/>')
        for spoke, value, x, y in points:
            out.append(f'<g fill="{one.colour}">{_marker(MARKERS[place % len(MARKERS)], x, y, 4.5)}'
                       f"<title>{html.escape(value_text(spokes[spoke], one, value))}</title></g>")
    # The scale stands between two spokes, so no point of a shape sits on its figures.
    x, y = _turn(0.5, count)
    for share in (25, 50, 75, 100):
        r = size.radius * share / 100
        out.append(f'<text x="{x * r:.1f}" y="{y * r:.1f}" font-size="{size.text}" text-anchor="middle" '
                   f'dominant-baseline="central" fill="currentColor" stroke="{paper}" stroke-width="4" '
                   f'paint-order="stroke">{share}</text>')
    for spoke, (x, y) in zip(spokes, icon_centres(count, size)):
        out.append(f'<image x="{x - size.icon / 2:.1f}" y="{y - size.icon / 2:.1f}" width="{size.icon}" '
                   f'height="{size.icon}" href="{icon_uri(spoke.goal, language)}">'
                   f"<title>{html.escape(spoke.note)}</title></image>")
    out.append("</svg>")
    return _legend(series) + "".join(out)
