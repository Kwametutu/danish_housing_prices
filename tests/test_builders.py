"""One offline fixture test per builder script, on tiny inputs written here.

Each test copies the builder into a temporary repository layout (so its ROOT, REPO and OUT point
there, never at the real ``data``), cuts the network off, and checks three things: the files it
claims come out with the right columns and keys; a second run gives the same bytes apart from the
date stamp; a planted fault is refused and leaves every file as it was.

Coverage, stated as run and not as hoped:

- ``build_transport.py``, ``build_green.py``, ``build_outlook.py``, ``fetch_overture.py``: the whole
  ``main`` is run (needs shapely; openpyxl for the outlook; pandas for Overture). Skipped cleanly
  when the package is missing.
- ``build_distances.py``: ``main`` is NOT run (it reads a map extract through osmium and needs
  pyproj and scipy). Only its helpers are tested: the OpenStreetMap handler, the municipality
  lookup, the Overture merge, the official-count download and ``spelling``. The module is imported
  with a stand-in ``osmium`` (and ``pyproj`` and ``scipy`` when they are absent), so the tests
  show the helpers' logic, not their behaviour against the real libraries.
- ``build_environment.py``: ``main`` is NOT run (it needs geopandas, geometry files and several
  downloads). Its helpers are tested with a stand-in ``geopandas``: ``folder``, ``fetch``, ``layer``
  (paging and the empty refusal), ``flood`` (curl outcomes), ``drawable`` (the no-shape cases only;
  drawing a shape needs real geopandas) and the outline guard in ``checked_outlines``.

The gaps the first run of these tests found (a mode with one way, an answer with no element, a country with
no forest, a key twice, a measure with no figure) were fixed in the builders; their tests stay as refusals.
"""

import csv
import importlib
import importlib.util
import itertools
import json
import os
import re
import shutil
import sys
import types
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"


def demanded() -> bool:
    """True where the suite gates publishing (the refresh job and the push hook set this)."""
    return os.environ.get("HOUSING_REQUIRE_BUILDER_DEPS") == "1"


def unavailable(reason: str):
    """A builder test that cannot run: a skip for a developer, a failure where the suite gates publishing."""
    if demanded():
        pytest.fail(f"{reason}; the builder tests must run here, so install the group: uv run --group builders pytest",
                    pytrace=False)
    pytest.skip(reason)


def need(name: str):
    """Import a package the builder tests use; ``unavailable`` when it is not installed."""
    try:
        return importlib.import_module(name)
    except ImportError as error:
        unavailable(f"{name} is not installed ({error})")
COUNTER = itertools.count()
STAMP = re.compile(rb'"(built|retrieved)":\s*"\d{4}-\d{2}-\d{2}"')


# ---------------------------------------------------------------- shared helpers

def square(code: str, west: float, south: float, size: float = 0.1) -> dict:
    """A municipality outline: a square of ``size`` degrees."""
    east, north = west + size, south + size
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Feature", "id": code, "properties": {"name": f"Town {code}"},
            "geometry": {"type": "Polygon", "coordinates": [ring]}}


def make_root(tmp_path: Path, towns: list | None = None) -> Path:
    """The folders the builders write into, and the municipality outlines they read."""
    for folder in ("scripts", "data/geo", "data/reference", "data/bronze", "data/gold"):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
    if towns is not None:
        (tmp_path / "data/geo/municipalities.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": towns}), encoding="utf-8")
    return tmp_path


def load_script(root: Path, name: str):
    """The builder, copied into ``root/scripts`` and imported from there."""
    target = root / "scripts" / f"{name}.py"
    shutil.copy(SCRIPTS / f"{name}.py", target)
    spec = importlib.util.spec_from_file_location(f"_builder_{name}_{next(COUNTER)}", target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(root: Path, normalise: bool = False) -> dict:
    """Every file under ``data`` with its bytes; ``normalise`` blanks the date stamps."""
    found = {}
    for path in sorted((root / "data").rglob("*")):
        if path.is_file():
            body = path.read_bytes()
            found[str(path.relative_to(root))] = STAMP.sub(rb'"\1": "DATE"', body) if normalise else body
    return found


def seed(root: Path, files: dict) -> None:
    """Old published files, so that a refusal can be seen to leave them alone."""
    for relative, body in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(body, encoding="utf-8")


class Answer:
    """What ``urllib.request.urlopen`` returns: a context manager with ``read``."""

    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self) -> bytes:
        return self.body


def no_sleep(monkeypatch) -> None:
    import time
    monkeypatch.setattr(time, "sleep", lambda _s: None)


def overpass(elements: list) -> bytes:
    return json.dumps({"version": 0.6, "elements": elements}).encode()


def way(ident: int, points: list, **tags) -> dict:
    """An Overpass way with geometry; ``points`` are (lon, lat)."""
    return {"type": "way", "id": ident, "tags": tags,
            "geometry": [{"lat": lat, "lon": lon} for lon, lat in points]}


def ring(west: float, south: float, east: float, north: float) -> list:
    return [(west, south), (east, south), (east, north), (west, north), (west, south)]


# ---------------------------------------------------------------- build_transport

TRANSPORT_TOWNS = [square("101", 12.40, 55.60), square("147", 12.50, 55.60), square("151", 9.00, 56.00)]


def node(ident: int, lon: float, lat: float, **tags) -> dict:
    return {"type": "node", "id": ident, "lon": lon, "lat": lat, "tags": tags}


TRANSPORT_LINES = [
    way(1, [(9.01, 56.01), (9.03, 56.04), (9.05, 56.05)], railway="rail"),
    way(2, [(9.05, 56.05), (9.08, 56.09), (9.09, 56.02)], railway="rail"),  # joins way 1
    way(3, [(9.01, 56.07), (9.04, 56.09)], railway="rail", operator="Veterantog"),  # heritage
    way(4, [(9.02, 56.02), (9.06, 56.02)], railway="rail", usage="industrial"),  # goods yard
    way(5, [(12.42, 55.62), (12.45, 55.65), (12.48, 55.68)], railway="subway"),
    way(6, [(12.52, 55.62), (12.55, 55.65)], railway="tram"),
    way(7, [(12.41, 55.61), (12.43, 55.66)], railway="light_rail"),  # in Greater Copenhagen: S-tog
    way(8, [(9.02, 56.03), (9.07, 56.08)], railway="rail", operator="Aarhus Letbane"),
    way(9, [(12.46, 55.61), (12.47, 55.63)], railway="subway"),  # two ways of each mode
    way(10, [(12.44, 55.63), (12.46, 55.69)], railway="light_rail"),
]
TRANSPORT_STATIONS = [
    node(1, 9.05, 56.05, railway="station", name="Aarhus H"),
    node(2, 9.0505, 56.0502, railway="station", station="light_rail", name="Aarhus Letbane"),
    node(3, 12.45, 55.65, railway="station", station="subway", name="Nørreport"),
    node(4, 12.451, 55.6505, railway="station", station="light_rail", name="Nørreport"),
    node(5, 12.4502, 55.6501, railway="station", station="subway", name="Nørreport"),  # mapped twice
    node(6, 9.07, 56.06, railway="station", name="Museum", operator="museum"),  # heritage
    node(7, 9.08, 56.07, railway="station"),  # no name
    node(8, 10.0, 57.0, railway="station", name="Outside"),  # in no municipality
    node(9, 12.55, 55.65, railway="halt", name="Ensom"),
    node(10, 9.09, 56.09, railway="station", name="Gammel", disused="yes"),
]


@pytest.fixture
def transport(tmp_path, monkeypatch):
    need("shapely")
    root = make_root(tmp_path, TRANSPORT_TOWNS)
    module = load_script(root, "build_transport")
    monkeypatch.setattr(sys, "argv", ["build_transport.py", str(root / "work")])
    return root, module


def fake_overpass(lines=TRANSPORT_LINES, stations=TRANSPORT_STATIONS):
    return lambda query, name, work: {"elements": lines if name == "lines.json" else stations}


def test_transport_writes_its_files_with_the_right_keys(transport, monkeypatch):
    root, module = transport
    monkeypatch.setattr(module, "fetch", fake_overpass())
    module.main()
    built = json.loads((root / "data/geo/transport.json").read_text(encoding="utf-8"))
    assert set(built) == {"source", "built", "lines", "stations"}
    assert set(built["lines"]) == {"rail", "stog", "light", "metro"}
    # Ways 1 and 2 join into one piece; the heritage and goods-yard ways are left out.
    assert [len(v) for k, v in built["lines"].items()] == [1, 2, 2, 2]
    assert built["lines"]["rail"][0][0] == [9.01, 56.01] and built["lines"]["rail"][0][-1] == [9.09, 56.02]
    assert all(round(x, 4) == x for piece in built["lines"]["rail"] for pair in piece for x in pair)
    keys = [(s["area"], s["name"], s["mode"], s["change"]) for s in built["stations"]]
    assert keys == [
        ("101", "Nørreport", "metro", True), ("101", "Nørreport", "stog", True),
        ("147", "Ensom", "rail", False),
        ("151", "Aarhus H", "rail", True), ("151", "Aarhus Letbane", "light", True),
    ], "heritage, unnamed, disused, outside and twice-mapped stations are dropped; near ones are marked"
    assert all(set(s) == {"name", "mode", "lat", "lon", "area", "change"} for s in built["stations"])
    stamp = json.loads((root / "data/reference/transport_source.json").read_text(encoding="utf-8"))
    assert set(stamp) == {"built", "source"} and stamp["built"] == built["built"]


def test_transport_twice_gives_the_same_bytes_apart_from_the_date(transport, monkeypatch):
    root, module = transport
    monkeypatch.setattr(module, "fetch", fake_overpass())
    module.main()
    first = snapshot(root, normalise=True)
    module.main()
    assert snapshot(root, normalise=True) == first


def test_transport_through_the_real_fetch_saves_the_answers_and_a_rerun_reads_them(transport, monkeypatch):
    """The real ``fetch`` with a stubbed network: answers are cached in WORKDIR and reused."""
    root, module = transport
    asked = []

    def urlopen(request, timeout=None):
        query = request.data.decode()
        asked.append(query)
        return Answer(overpass(TRANSPORT_LINES if "way%28area" in query else TRANSPORT_STATIONS))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    module.main()
    assert len(asked) == 2 and {p.name for p in (root / "work").iterdir()} == {"lines.json", "stations.json"}
    first = snapshot(root, normalise=True)
    module.main()
    assert len(asked) == 2, "a rerun reuses the saved answers"
    assert snapshot(root, normalise=True) == first
    monkeypatch.setattr(module, "fetch", fake_overpass())
    module.main()
    assert snapshot(root, normalise=True) == first, "the real fetch and the in-memory answers agree"


@pytest.mark.parametrize("body", [b"", b'{"version": 0.6}',
                                  b'{"elements": [], "remark": "runtime error: Query timed out"}',
                                  b'{"elements": [{"type": "way"}], "remark": "out of memory"}'])
def test_transport_fetch_refuses_an_empty_or_cut_answer_and_saves_nothing(transport, monkeypatch, tmp_path, body):
    """Planted fault: an answer with no elements, or with a remark (a time-out). Refused (build_transport.py line 56)."""
    _, module = transport
    asked = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: asked.append(1) or Answer(body))
    work = tmp_path / "w"
    work.mkdir()
    for _ in range(2):
        with pytest.raises(SystemExit):
            module.fetch(module.LINES, "lines.json", work)
    assert not (work / "lines.json").exists()
    assert len(asked) == 2, "a rerun asks the network again"


def test_transport_fetch_tries_a_busy_service_again_but_not_a_refusal(transport, monkeypatch, tmp_path):
    _, module = transport
    no_sleep(monkeypatch)
    work = tmp_path / "w"
    work.mkdir()
    replies = [urllib.error.HTTPError("u", 503, "busy", {}, None), Answer(overpass([node(1, 9.0, 56.0)]))]

    def urlopen(request, timeout=None):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert len(module.fetch("q", "a.json", work)["elements"]) == 1
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: (_ for _ in ()).throw(
        urllib.error.HTTPError("u", 403, "no", {}, None)))
    with pytest.raises(urllib.error.HTTPError):
        module.fetch("q", "b.json", work)
    assert not (work / "b.json").exists()


@pytest.mark.parametrize("which", ["lines", "stations"])
def test_transport_a_cut_answer_leaves_the_published_files_alone(transport, monkeypatch, which):
    """Planted fault: the stations (or the lines) come back with a remark. Nothing under data changes (build_transport.py line 56)."""
    root, module = transport
    seed(root, {"data/geo/transport.json": '{"old": 1}', "data/reference/transport_source.json": '{"built": "2026-01-01"}'})
    before = snapshot(root)

    def urlopen(request, timeout=None):
        mine = ("way%28area" in request.data.decode()) == (which == "lines")
        return Answer(b'{"elements": [], "remark": "timed out"}' if mine else overpass([]))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(SystemExit):
        module.main()
    assert snapshot(root) == before


def test_transport_an_unknown_railway_kind_stops_the_build_and_writes_nothing(transport, monkeypatch):
    """Planted fault: a new ``railway`` value in the lines. ``LINE_MODE[...]`` raises (build_transport.py line 77)."""
    root, module = transport
    seed(root, {"data/geo/transport.json": "old"})
    before = snapshot(root)
    monkeypatch.setattr(module, "fetch", fake_overpass(lines=[way(1, [(9.0, 56.0), (9.1, 56.1)], railway="monorail")]))
    with pytest.raises(KeyError):
        module.main()
    assert snapshot(root) == before


def test_transport_a_mode_with_a_single_way_is_built(transport):
    _, module = transport
    found = module.lines_by_mode([way(1, [(12.41, 55.61), (12.43, 55.66)], railway="subway")])
    assert len(found["metro"]) == 1


def test_transport_refuses_an_answer_with_no_elements(transport, monkeypatch):
    root, module = transport
    seed(root, {"data/geo/transport.json": "old network"})
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: Answer(overpass([])))
    with pytest.raises(SystemExit):
        module.main()
    assert (root / "data/geo/transport.json").read_text() == "old network"


# ---------------------------------------------------------------- build_green

GREEN_TOWNS = [square("101", 12.40, 55.60), square("147", 12.50, 55.60), square("151", 9.00, 56.00)]
GREEN_ANSWERS = {
    "forest": [
        way(1, ring(12.42, 55.62, 12.46, 55.66), natural="wood"),  # 16% of 101
        way(2, ring(12.45, 55.65, 12.451, 55.651)),  # under 3 ha: dropped
        {"type": "relation", "id": 3, "members": [  # a ring with a hole: 12% of 151
            {"role": "outer", "geometry": [{"lat": lat, "lon": lon} for lon, lat in ring(9.02, 56.02, 9.06, 56.06)]},
            {"role": "inner", "geometry": [{"lat": lat, "lon": lon} for lon, lat in ring(9.03, 56.03, 9.05, 56.05)]}]},
    ],
    "heath": [way(10, ring(12.52, 55.62, 12.58, 55.68))],  # 36% of 147
    "lake": [way(20, ring(12.47, 55.67, 12.49, 55.69))],  # 4% of 101
    "beach": [way(30, [(12.42, 55.61), (12.46, 55.61)])],  # 0.04 degrees of shore, about 2.5 km
}


@pytest.fixture
def green(tmp_path, monkeypatch):
    need("shapely")
    root = make_root(tmp_path, GREEN_TOWNS)
    module = load_script(root, "build_green")
    monkeypatch.setattr(sys, "argv", ["build_green.py", str(root / "work")])
    no_sleep(monkeypatch)
    return root, module


def fake_tiles(answers=GREEN_ANSWERS):
    """Every kind's elements arrive in tile 0; the other tiles are empty."""
    def fetch(query, name, work, attempts=9):
        kind, _, tile = name.removesuffix(".json").partition("_")
        return {"elements": answers.get(kind, []) if tile == "0" else []}
    return fetch


def test_green_writes_its_files_with_the_right_columns_and_shares(green, monkeypatch):
    root, module = green
    monkeypatch.setattr(module, "fetch", fake_tiles())
    module.main()
    with open(root / "data/reference/green_shares.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == ["area_code", "forest", "heath", "lake", "beach_km"]
    shares = {r["area_code"]: r for r in rows}
    assert set(shares) == {"101", "147", "151"}
    assert float(shares["101"]["forest"]) == pytest.approx(16.0, abs=0.1), "the 1 ha wood is dropped"
    assert float(shares["101"]["lake"]) == pytest.approx(4.0, abs=0.1)
    assert float(shares["101"]["beach_km"]) == pytest.approx(2.5, abs=0.1)
    assert float(shares["147"]["heath"]) == pytest.approx(36.0, abs=0.1)
    assert float(shares["151"]["forest"]) == pytest.approx(12.0, abs=0.1), "the hole is cut out"
    # A municipality with nothing of a kind is 0.0, written out, never blank.
    assert shares["147"]["forest"] == "0.0" and shares["147"]["lake"] == "0.0" and shares["151"]["beach_km"] == "0.0"
    assert all(v != "" for r in rows for v in r.values())
    files = sorted(p.name for p in (root / "data/geo/green").iterdir())
    assert files == ["101.json", "147.json", "151.json"]
    layers = {p.stem: sorted({f["properties"]["layer"] for f in json.loads(p.read_text())["features"]})
              for p in (root / "data/geo/green").iterdir()}
    assert layers == {"101": ["beach", "forest", "lake"], "147": ["heath"], "151": ["forest"]}
    one = json.loads((root / "data/geo/green/101.json").read_text())
    assert one["type"] == "FeatureCollection"
    assert all(f["geometry"]["type"] in ("Polygon", "MultiPolygon") for f in one["features"])
    source = json.loads((root / "data/reference/green_source.json").read_text())
    assert set(source) == {"built", "source", "kept"} and set(source["kept"]) == {"forest", "heath", "lake", "beach"}


def test_green_twice_gives_the_same_bytes_apart_from_the_date(green, monkeypatch):
    root, module = green
    monkeypatch.setattr(module, "fetch", fake_tiles())
    module.main()
    first = snapshot(root, normalise=True)
    module.main()
    assert snapshot(root, normalise=True) == first


def test_green_through_the_real_fetch_matches_and_a_rerun_reads_the_saved_answers(green, monkeypatch):
    """The real ``fetch`` with a stubbed network, tile by tile; a rerun makes no request."""
    root, module = green
    asked = []

    def urlopen(request, timeout=None):
        query = urllib.parse.parse_qs(request.data.decode())["data"][0]
        asked.append(query)
        kind = {"wood": "forest", "heath": "heath", "water": "lake", "beach": "beach"}[
            re.search(r'"natural"="(\w+)"', query).group(1)]
        first_tile = f"({module.TILES[0][0]},{module.TILES[0][1]}," in query
        return Answer(overpass(GREEN_ANSWERS[kind] if first_tile else []))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    module.main()
    assert len(asked) == 4 * len(module.TILES) and len(list((root / "work").iterdir())) == len(asked)
    first = snapshot(root, normalise=True)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("the network was used again"))
    module.main()
    assert snapshot(root, normalise=True) == first
    monkeypatch.setattr(module, "fetch", fake_tiles())
    module.main()
    assert snapshot(root, normalise=True) == first, "the real fetch and the in-memory answers agree"


@pytest.mark.parametrize("body", [b"", b'{"version": 0.6}', b'{"elements": [], "remark": "runtime error: timed out"}'])
def test_green_fetch_refuses_a_cut_answer_saves_nothing_and_asks_again(green, monkeypatch, tmp_path, body):
    """Planted fault: no elements or a remark on every server. NoAnswer, no cache file (build_green.py lines 64 and 71)."""
    _, module = green
    asked = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: asked.append(r.full_url) or Answer(body))
    work = tmp_path / "w"
    work.mkdir()
    for _ in range(2):
        with pytest.raises(module.NoAnswer):
            module.fetch("q", "x.json", work, attempts=4)
    assert not (work / "x.json").exists() and len(asked) == 8
    assert asked[:3] == module.SERVERS, "each attempt tries the next server"


def test_green_fetch_moves_on_from_a_down_server_but_stops_at_a_refusal(green, monkeypatch, tmp_path):
    _, module = green
    work = tmp_path / "w"
    work.mkdir()
    replies = [urllib.error.URLError("down"), Answer(overpass([{"type": "way", "id": 1}]))]
    used = []

    def urlopen(request, timeout=None):
        used.append(request.full_url)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert module.fetch("q", "a.json", work)["elements"] == [{"type": "way", "id": 1}]
    assert used == module.SERVERS[:2] and (work / "a.json").exists()
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: (_ for _ in ()).throw(
        urllib.error.HTTPError("u", 400, "bad query", {}, None)))
    with pytest.raises(urllib.error.HTTPError):
        module.fetch("q", "b.json", work)
    assert not (work / "b.json").exists()


def test_green_a_failed_tile_leaves_the_published_files_alone(green, monkeypatch):
    """Planted fault: every server fails for one box and its pieces. NoAnswer, nothing written (build_green.py lines 71 and 133)."""
    root, module = green
    seed(root, {"data/reference/green_shares.csv": "old\n", "data/geo/green/101.json": "old"})
    before = snapshot(root)

    good = fake_tiles()

    def fetch(query, name, work, attempts=9):
        if name.startswith("heath_3"):
            raise module.NoAnswer(name)
        return good(query, name, work, attempts)

    monkeypatch.setattr(module, "fetch", fetch)
    with pytest.raises(module.NoAnswer):
        module.main()
    assert snapshot(root) == before


def test_green_a_remark_on_every_server_through_main_writes_and_saves_nothing(green, monkeypatch):
    """Planted fault: the service answers every request with a time-out remark (build_green.py lines 64, 71 and 133)."""
    root, module = green
    seed(root, {"data/reference/green_shares.csv": "old\n"})
    before = snapshot(root)
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda r, timeout=None: Answer(b'{"elements": [], "remark": "timed out"}'))
    with pytest.raises(module.NoAnswer):
        module.main()
    assert snapshot(root) == before and not list((root / "work").iterdir())


def test_green_refuses_a_country_with_nothing_in_it(green, monkeypatch):
    root, module = green
    seed(root, {"data/reference/green_shares.csv": "old\n"})
    monkeypatch.setattr(module, "fetch", fake_tiles({}))
    with pytest.raises((SystemExit, module.NoAnswer)):
        module.main()
    assert (root / "data/reference/green_shares.csv").read_text() == "old\n"


# ---------------------------------------------------------------- build_outlook

OUTLOOK_HEADER = ["Area type", "Area name", "Season", "Indicator ID and name", "Emissions scenario", "Time period",
                  "Median", "10th pct.", "90th pct.", "Median (change)", "10th pct (change)",
                  "90th pct. (change)", "Units (change)"]
INDICATORS = ["001 Mean temperature", "101 Precipitation", "107 Cloudbursts", "008 Heatwave days", "010 Frost days"]
SCENARIOS = ["Low (RCP2.6)", "Medium (RCP4.5)", "Very-high (RCP8.5)"]
PERIODS = ["2011-2040", "2041-2070", "2071-2100"]
FILE_NAME = "DMI_Klimaatlas_v2025a_All-indicators.xlsx"
NUTS_ROWS = [("084", "1", "Capital Region of Denmark")] + [(f"{100 + i}", "3", f"Kommune {i:02d}") for i in range(1, 98)]
AREAS = [f"Kommune {i:02d}" for i in range(1, 98)] + ["Vesthimmerland", "Denmark"]


def outlook_grid() -> list:
    """99 areas x 5 measures x 10 rows (a reference and three scenarios in three periods)."""
    rows = []
    for k, area in enumerate(AREAS):
        for m, indicator in enumerate(INDICATORS):
            base = 1.0 + k * 0.01 + m
            rows.append(["Municipality", area, "All year", indicator, "Reference", "1991-2020",
                         base, base - 0.5, base + 0.5, None, None, None, "%"])
            for s, scenario in enumerate(SCENARIOS):
                for p, period in enumerate(PERIODS):
                    value = base + 0.1 * (s + 1) * (p + 1)
                    rows.append(["Municipality", area, "All year", indicator, scenario, period,
                                 value, value - 0.5, value + 0.5, 1.2345 * (s + 1), 0.5, 2.5, "%"])
    # Rows the builder must leave alone.
    rows.append(["Region", "Capital Region", "All year", INDICATORS[0], "Reference", "1991-2020", 9, 9, 9, 9, 9, 9, "%"])
    rows.append(["Municipality", "Kommune 01", "Winter", INDICATORS[0], "Reference", "1991-2020", 9, 9, 9, 9, 9, 9, "%"])
    rows.append(["Municipality", "Kommune 01", "All year", "999 Other", "Reference", "1991-2020", 9, 9, 9, 9, 9, 9, "%"])
    return rows


def write_book(path: Path, rows: list, header=OUTLOOK_HEADER, sheet: str = "Data") -> Path:
    import openpyxl
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = sheet
    ws.append(["DMI Climate Atlas, all indicators"])
    ws.append([None])
    ws.append(["Read the notes first."])
    if header is not None:
        ws.append(list(header))
    for row in rows:
        ws.append(row)
    book.save(path)
    return path


@pytest.fixture
def outlook(tmp_path):
    need("openpyxl")
    root = make_root(tmp_path)
    module = load_script(root, "build_outlook")
    with open(root / "data/bronze/nuts_v1_2007_dk.csv", "w", encoding="utf-8-sig", newline="") as handle:
        out = csv.writer(handle, delimiter=";")
        out.writerow(["SEQUENCE", "CODE", "LEVEL", "TITLE"])
        for n, (code, level, title) in enumerate(NUTS_ROWS, 1):
            out.writerow([n, code, level, title])
    return root, module


def run_outlook(root, module, rows=None, name=FILE_NAME, **book):
    path = write_book(root / name, outlook_grid() if rows is None else rows, **book)
    module.main(str(path))


def test_outlook_writes_the_table_with_the_right_columns_and_keys(outlook):
    root, module = outlook
    run_outlook(root, module)
    with open(root / "data/reference/climate_outlook.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == module.COLUMNS
    assert len(rows) == 99 * 5 * 10 == 4950
    keys = [(r["area_code"], r["measure"], r["scenario"], r["period"]) for r in rows]
    assert len(set(keys)) == len(keys), "one row per area, measure, scenario and period"
    assert {r["area_code"] for r in rows} >= {"000", "820", "101", "197"} and len({r["area_code"] for r in rows}) == 99
    assert {r["measure"] for r in rows} == {"temperature", "rain", "cloudbursts", "heatwave_days", "frost_days"}
    assert {r["scenario"] for r in rows} == {"reference", "low", "medium", "high"}
    assert {r["version"] for r in rows} == {"v2025a"}
    one = next(r for r in rows if (r["area_code"], r["measure"], r["scenario"], r["period"])
               == ("101", "temperature", "low", "2011-2040"))
    assert (one["value"], one["value_low"], one["value_high"]) == ("1.10", "0.60", "1.60")
    assert (one["change"], one["change_low"], one["change_high"], one["change_unit"]) == ("1.23", "0.50", "2.50", "%")
    ref = next(r for r in rows if r["scenario"] == "reference")
    assert ref["change"] == "" and ref["period"] == "1991-2020", "a blank cell stays blank"
    source = json.loads((root / "data/reference/outlook_source.json").read_text())
    assert source["version"] == "v2025a" and set(source) == {"source", "version", "retrieved", "doi"}
    assert (root / "data/reference/climate_outlook.csv").read_bytes().count(b"\r") == 0


def test_outlook_twice_gives_the_same_bytes_apart_from_the_date(outlook):
    root, module = outlook
    run_outlook(root, module)
    first = snapshot(root, normalise=True)
    run_outlook(root, module)
    assert snapshot(root, normalise=True) == first


def drop_area(rows):
    return [r for r in rows if r[1] != "Kommune 05"]


def drop_one_row(rows):
    return rows[:7] + rows[8:]


def blank_median(rows):
    rows = [list(r) for r in rows]
    rows[0][6] = "n/a"
    return rows


def unknown_area(rows):
    return rows + [["Municipality", "Atlantis", "All year", INDICATORS[0], "Reference", "1991-2020", 1, 1, 1, 1, 1, 1, "%"]]


def new_scenario(rows):
    return [[*r[:4], "Medium (RCP4.5) v2" if r[4] == "Low (RCP2.6)" else r[4], *r[5:]] for r in rows]


@pytest.mark.parametrize("fault, rows, header, name, error", [
    ("a municipality is missing (build_outlook.py line 95: 99 areas)", drop_area, OUTLOOK_HEADER, FILE_NAME, SystemExit),
    ("a period is missing (build_outlook.py line 95: row count)", drop_one_row, OUTLOOK_HEADER, FILE_NAME, SystemExit),
    ("a column is renamed (the lookup of the Median column, build_outlook.py line 85)", lambda r: r,
     [("Median value" if h == "Median" else h) for h in OUTLOOK_HEADER], FILE_NAME, KeyError),
    ("a cell cannot be read as a number (number(), build_outlook.py line 49)", blank_median, OUTLOOK_HEADER, FILE_NAME, ValueError),
    ("an area name is not in the classification (build_outlook.py line 90)", unknown_area, OUTLOOK_HEADER, FILE_NAME, SystemExit),
    ("a scenario has a new name (SCENARIOS[...], build_outlook.py line 84)", new_scenario, OUTLOOK_HEADER, FILE_NAME, KeyError),
    ("the header row is missing (build_outlook.py line 70)", lambda r: r, None, FILE_NAME, SystemExit),
    ("the version is not in the file name (build_outlook.py line 56)", lambda r: r, OUTLOOK_HEADER, "atlas.xlsx", SystemExit),
])
def test_outlook_refuses_a_planted_fault_and_writes_nothing(outlook, fault, rows, header, name, error):
    root, module = outlook
    seed(root, {"data/reference/climate_outlook.csv": "old\n", "data/reference/outlook_source.json": "{}\n"})
    before = snapshot(root)
    with pytest.raises(error):
        run_outlook(root, module, rows(outlook_grid()), name=name, header=header)
    assert snapshot(root) == before, fault


def test_outlook_refuses_a_key_that_appears_twice(outlook):
    root, module = outlook
    rows = outlook_grid()
    rows[8] = list(rows[7])
    seed(root, {"data/reference/climate_outlook.csv": "old\n"})
    with pytest.raises((SystemExit, ValueError)):
        run_outlook(root, module, rows)
    assert (root / "data/reference/climate_outlook.csv").read_text() == "old\n"


def test_outlook_refuses_a_measure_with_no_figures(outlook):
    root, module = outlook
    rows = [list(r) for r in outlook_grid()]
    for r in rows:
        if str(r[3]).startswith("010"):
            r[6] = None
    seed(root, {"data/reference/climate_outlook.csv": "old\n"})
    with pytest.raises((SystemExit, ValueError)):
        run_outlook(root, module, rows)
    assert (root / "data/reference/climate_outlook.csv").read_text() == "old\n"


# ---------------------------------------------------------------- fetch_overture

OVERTURE_FRAME = {
    "id": ["a1", "b2", "c3"], "name": ["Solen", "Månen", None], "category": ["preschool"] * 3,
    "confidence": [0.9, 0.7, 0.65], "status": ["open", "open", None],
    "lon": [12.5, 10.2, 9.9], "lat": [55.7, 56.1, 57.0], "dataset": ["meta", "msft", "foursquare"],
}


class FakeDuckdb(types.ModuleType):
    """A ``duckdb`` whose ``connect().execute(...).df()`` answers with a given frame."""

    def __init__(self, frame=None, fail=None):
        super().__init__("duckdb")
        self.frame, self.fail, self.sql = frame, fail, []

    def connect(self):
        owner = self

        class Connection:
            def execute(self, sql):
                owner.sql.append(sql)
                if owner.fail:
                    raise owner.fail
                return self

            def df(self):
                return owner.frame

        return Connection()


@pytest.fixture
def overture(tmp_path, monkeypatch):
    pd = need("pandas")
    root = make_root(tmp_path)
    fake = FakeDuckdb(pd.DataFrame(OVERTURE_FRAME))
    monkeypatch.setitem(sys.modules, "duckdb", fake)
    return root, load_script(root, "fetch_overture"), fake, pd


def test_overture_writes_the_places_and_the_source_note(overture):
    root, module, fake, pd = overture
    module.main("2026-12-16.0")
    out = root / "data/reference"
    found = pd.read_csv(out / "overture_daycare.csv")
    assert list(found.columns) == list(OVERTURE_FRAME) and len(found) == 3
    note = json.loads((out / "overture_source.json").read_text())
    assert note["release"] == "2026-12-16.0" and note["rows"] == 3 and note["categories"] == list(module.CATEGORIES)
    assert set(note) == {"source", "release", "licence", "categories", "rows"}
    asked = fake.sql[-1]
    assert "release/2026-12-16.0/theme=places" in asked and "'preschool'" in asked and "ORDER BY id" in asked
    assert f"BETWEEN {module.BOX[0]} AND {module.BOX[2]}" in asked


def test_overture_twice_gives_the_same_bytes_and_the_default_release_is_the_pinned_one(overture):
    root, module, fake, _ = overture
    module.main()
    first = snapshot(root)
    module.main()
    assert snapshot(root) == first
    assert f"release/{module.RELEASE}/" in fake.sql[-1]
    assert json.loads((root / "data/reference/overture_source.json").read_text())["release"] == module.RELEASE


def test_overture_an_empty_release_is_refused_and_writes_nothing(overture):
    """Planted fault: a release with no day-care places (the layout changed). SystemExit (fetch_overture.py line 41)."""
    root, module, fake, pd = overture
    fake.frame = pd.DataFrame({c: [] for c in OVERTURE_FRAME})
    seed(root, {"data/reference/overture_daycare.csv": "old\n", "data/reference/overture_source.json": "{}\n"})
    before = snapshot(root)
    with pytest.raises(SystemExit):
        module.main("2026-12-16.0")
    assert snapshot(root) == before


def test_overture_a_failed_query_writes_nothing(overture):
    """Planted fault: the S3 read fails part way. The error is not swallowed (fetch_overture.py line 32)."""
    root, module, fake, _ = overture
    fake.fail = OSError("connection reset")
    with pytest.raises(OSError):
        module.main("2026-12-16.0")
    assert snapshot(root) == {} and not (root / "data/reference/overture_daycare.csv").exists()


# ---------------------------------------------------------------- build_distances (helpers only)

def stand_in(mp, name: str, **attrs) -> None:
    """Put a minimal module in place when the real package is not installed."""
    try:
        importlib.import_module(name)
    except ImportError:
        module = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(module, key, value)
        mp.setitem(sys.modules, name, module)


@pytest.fixture(scope="module")
def build_distances():
    need("shapely")
    need("pandas")
    np = need("numpy")

    class SimpleHandler:
        def __init__(self) -> None:
            pass

    class InvalidLocationError(Exception):
        pass

    class Transformer:
        """Degrees to a rough local metre grid; only distances matter to the tests."""

        @staticmethod
        def from_crs(*_a, **_k):
            return Transformer()

        def transform(self, x, y):
            return np.asarray(x) * 65_000.0, np.asarray(y) * 111_000.0

    with pytest.MonkeyPatch.context() as mp:
        stand_in(mp, "osmium", SimpleHandler=SimpleHandler, InvalidLocationError=InvalidLocationError,
                 io=types.SimpleNamespace())
        stand_in(mp, "pyproj", Transformer=Transformer)
        stand_in(mp, "scipy")
        stand_in(mp, "scipy.spatial", cKDTree=object)
        spec = importlib.util.spec_from_file_location("_builder_build_distances", SCRIPTS / "build_distances.py")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except ImportError as error:  # nothing is claimed for a module that does not import
            unavailable(f"build_distances cannot be imported even with stand-ins: {error}")
        yield module


class Spot:
    """An OpenStreetMap node of a way, with a position that may be invalid."""

    def __init__(self, lon, lat, valid=True, error=None):
        self.lon, self.lat, self.valid_, self.error = lon, lat, valid, error
        self.location = self

    def valid(self):
        if self.error:
            raise self.error
        return self.valid_


def test_distances_the_handler_sorts_places_into_addresses_day_care_and_schools(build_distances):
    handler = build_distances.Sites()

    def add(**tags):
        handler.node(types.SimpleNamespace(tags=tags, location=types.SimpleNamespace(lon=12.5, lat=55.6)))

    add(amenity="kindergarten", name="Solen")
    add(name="Vuggestuen Regnbuen")
    add(amenity="school", name="Bakkeskolen")
    add(amenity="school", name="Ungdomsskolen")  # not where a child goes in the morning
    add(amenity="school", name="Ry Efterskole")
    add(**{"addr:postcode": "8000 Aarhus C", "addr:housenumber": "4"})
    add(**{"addr:postcode": "8000"})  # no house number: not an address
    add()  # no tags at all
    assert [(k, n) for k, n, *_ in handler.sites] == [("daycare", "Solen"), ("daycare", "Vuggestuen Regnbuen"),
                                                      ("school", "Bakkeskolen")]
    assert handler.addresses == [(12.5, 55.6, "8000")]


def test_distances_a_way_is_placed_at_the_centre_of_its_valid_points(build_distances):
    handler = build_distances.Sites()
    handler.way(types.SimpleNamespace(tags={"amenity": "kindergarten", "name": "Stuen"},
                                      nodes=[Spot(12.0, 55.0), Spot(12.2, 55.2), Spot(99, 99, valid=False)]))
    handler.way(types.SimpleNamespace(tags={"foo": "bar"}, nodes=[Spot(1, 1)]))  # nothing to read from it
    handler.way(types.SimpleNamespace(tags={"amenity": "kindergarten"},
                                      nodes=[Spot(1, 1, error=build_distances.osmium.InvalidLocationError())]))
    handler.way(types.SimpleNamespace(tags={"amenity": "kindergarten"}, nodes=[Spot(1, 1, valid=False)]))
    assert handler.sites == [("daycare", "Stuen", pytest.approx(12.1), pytest.approx(55.1))]


def test_distances_municipality_of_gives_the_code_or_nothing(build_distances):
    import numpy as np
    from shapely.geometry import box
    found = build_distances.municipality_of(
        np.array([12.45, 12.55, 13.5]), np.array([55.65, 55.65, 55.65]),
        [box(12.4, 55.6, 12.5, 55.7), box(12.5, 55.6, 12.6, 55.7)], ["101", "147"])
    assert list(found) == ["101", "147", ""]


def test_distances_spelling_folds_danish_letters(build_distances):
    assert build_distances.spelling("Ærø Høje-Taastrup Åbenrå") == "aeroe hoeje-taastrup aabenraa"


def test_distances_overture_places_are_added_where_the_map_lacks_them(build_distances, monkeypatch, tmp_path):
    import pandas as pd
    from shapely.geometry import box
    monkeypatch.setattr(build_distances, "OUT", tmp_path)
    pd.DataFrame({
        "id": list("abcde"),
        "name": ["Børnehaven Solen", "Vuggestuen Stjernen", "Børnehaven Udenfor", "Børnehaven Lukket", "Dagplejen Mette"],
        "category": ["preschool"] * 5, "confidence": [0.9] * 5,
        "status": ["open", "open", "open", "closed", "open"],
        "lon": [12.4502, 12.47, 12.9, 12.48, 12.46], "lat": [55.65, 55.67, 55.65, 55.66, 55.66],
        "dataset": ["meta"] * 5}).to_csv(tmp_path / "overture_daycare.csv", index=False)
    sites = pd.DataFrame({"kind": ["daycare", "school"], "name": ["Solen", "Skolen"], "lon": [12.45, 12.46],
                          "lat": [55.65, 55.64], "area_code": ["101", "101"], "source": ["OpenStreetMap"] * 2})
    out = build_distances.add_overture(sites, [box(12.4, 55.6, 12.5, 55.7)], ["101"])
    added = out[out.source == "Overture Maps"]
    assert list(added.name) == ["Vuggestuen Stjernen"], "near an OSM site, outside, closed and childminder places are not added"
    assert list(out.columns) == ["kind", "name", "lon", "lat", "area_code", "source"]
    assert list(added.kind) == ["daycare"] and list(added.area_code) == ["101"] and len(out) == 3


INFO = {"variables": [
    {"id": "BLSTKOM", "values": []},
    {"id": "PASTIL", "values": [{"id": "1", "text": "Day nursery at unit level"}, {"id": "2", "text": "Other"}]},
    {"id": "EJERFORM", "values": [{"id": "0", "text": "All type of ownership"}]},
    {"id": "Tid", "values": [{"id": "2024", "text": "2024"}, {"id": "2025", "text": "2025"}]}]}


def statbank(monkeypatch, info=INFO, csv_text="﻿BLSTKOM;INDHOLD\nAll Denmark;30\nCopenhagen;20\nAarhus;10\n"):
    sent = []

    def urlopen(request, timeout=None):
        sent.append((request.full_url, json.loads(request.data)))
        return Answer(json.dumps(info).encode() if "tableinfo" in request.full_url else csv_text.encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return sent


def test_distances_the_official_count_asks_for_the_newest_year_and_leaves_out_the_total(build_distances, monkeypatch):
    sent = statbank(monkeypatch)
    units = build_distances.official_units()
    assert units.to_dict() == {"Copenhagen": 20.0, "Aarhus": 10.0}
    variables = {v["code"]: v["values"] for v in sent[-1][1]["variables"]}
    assert variables == {"BLSTKOM": ["*"], "PASTIL": ["1"], "EJERFORM": ["0"], "Tid": ["2025"]}


def test_distances_a_renamed_option_in_the_official_table_stops_the_build(build_distances, monkeypatch):
    """Planted fault: Statistics Denmark renames the day-nursery option. KeyError at the lookup of its code."""
    info = json.loads(json.dumps(INFO))
    info["variables"][1]["values"][0]["text"] = "Day care at unit level"
    statbank(monkeypatch, info=info)
    with pytest.raises(KeyError):
        build_distances.official_units()


# ---------------------------------------------------------------- build_environment (helpers only)

@pytest.fixture(scope="module")
def build_environment():
    need("shapely")
    pd = need("pandas")

    class GeoDataFrame(pd.DataFrame):
        @classmethod
        def from_features(cls, features, crs=None):
            return cls([f["properties"] for f in features])

    with pytest.MonkeyPatch.context() as mp:
        stand_in(mp, "geopandas", GeoDataFrame=GeoDataFrame, GeoSeries=pd.Series,
                 read_file=None, sjoin_nearest=None)
        mp.syspath_prepend(str(SCRIPTS))
        mp.syspath_prepend(str(REPO))
        spec = importlib.util.spec_from_file_location("_builder_build_environment", SCRIPTS / "build_environment.py")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except ImportError as error:
            unavailable(f"build_environment cannot be imported even with a stand-in geopandas: {error}")
        yield module
    for name in ("build_map",):  # bound to the stand-in; do not leave it for other tests
        sys.modules.pop(name, None)


def test_environment_folder_names_follow_the_states_spelling(build_environment):
    assert build_environment.folder("Copenhagen") == "koebenhavn"
    assert build_environment.folder("Lyngby-Taarbæk") == "lyngby_taarbaek"
    assert build_environment.folder("Ærø") == "aeroe"
    assert build_environment.folder("Ringkøbing Skjern") == "ringkoebing_skjern"


def test_environment_fetch_saves_once_retries_and_leaves_no_file_on_failure(build_environment, monkeypatch, tmp_path):
    no_sleep(monkeypatch)
    calls = []

    def urlopen(request, timeout=None):
        calls.append(request.full_url)
        return Answer(b"body")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    target = tmp_path / "a.json"
    assert build_environment.fetch("http://x/a", target) == target and target.read_bytes() == b"body"
    build_environment.fetch("http://x/a", target)
    assert len(calls) == 1, "a file already held is not fetched twice"

    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(OSError):
        build_environment.fetch("http://x/b", tmp_path / "b.json")
    assert not (tmp_path / "b.json").exists()


def test_environment_layer_reads_page_after_page_until_a_short_page(build_environment, monkeypatch, tmp_path):
    asked = []

    def fake_fetch(url, path):
        start = int(re.search(r"startIndex=(\d+)", url).group(1))
        asked.append(start)
        count = {0: 5000, 5000: 2}.get(start, 0)
        path.write_text(json.dumps({"features": [{"properties": {"n": start + i}} for i in range(count)]}))
        return path

    monkeypatch.setattr(build_environment, "fetch", fake_fetch)
    found = build_environment.layer(tmp_path, "http://x", "dai:habitat_omr")
    assert len(found) == 5002 and found.n.is_unique and asked == [0, 5000]


def test_environment_layer_with_no_features_is_refused(build_environment, monkeypatch, tmp_path):
    """Planted fault: the server answers with an empty feature list. SystemExit (build_environment.py line 95)."""
    def fake_fetch(url, path):
        path.write_text('{"features": []}')
        return path

    monkeypatch.setattr(build_environment, "fetch", fake_fetch)
    with pytest.raises(SystemExit):
        build_environment.layer(tmp_path, "http://x", "dai:habitat_omr")


def test_environment_flood_remembers_a_missing_file_and_cleans_up_a_failed_download(build_environment, monkeypatch, tmp_path):
    from shapely.geometry import box
    codes, ran = iter([78, 56, 0]), []

    def run(command, **_):
        ran.append(command)
        path = Path(command[command.index("-o") + 1])
        path.write_bytes(b"partial")
        return types.SimpleNamespace(returncode=next(codes))

    monkeypatch.setattr(build_environment.subprocess, "run", run)
    assert build_environment.flood(tmp_path, "Ærø") is None
    assert (tmp_path / "flood_aeroe.none").exists() and not (tmp_path / "flood_aeroe.gpkg").exists()
    assert build_environment.flood(tmp_path, "Ærø") is None and len(ran) == 1, "the missing file is not asked for again"
    with pytest.raises(SystemExit):  # curl fails for another reason: no half file is kept
        build_environment.flood(tmp_path, "Odense")
    assert not (tmp_path / "flood_odense.gpkg").exists()

    shapes = types.SimpleNamespace(geometry=types.SimpleNamespace(
        make_valid=lambda: [box(0, 0, 1, 1), box(1, 0, 2, 1)]))
    monkeypatch.setattr(build_environment.gpd, "read_file",
                        lambda path: types.SimpleNamespace(to_crs=lambda crs: shapes), raising=False)
    zone = build_environment.flood(tmp_path, "Aarhus")
    assert zone.area == pytest.approx(2.0) and ran[-1][-1].endswith("/aarhus/hav_farekort.gpkg")


def test_environment_drawable_gives_nothing_for_no_shape_or_specks(build_environment):
    from shapely.geometry import box
    assert build_environment.drawable(None) is None
    assert build_environment.drawable(box(0, 0, 50, 50)) is None  # 2,500 m2, under SMALLEST


class Outlines:
    """The few things ``checked_outlines`` asks of a table of outlines."""

    def __init__(self, areas_km2: dict):
        import pandas as pd
        self.index = pd.Index(list(areas_km2))
        self.area = pd.Series({k: v * 1e6 for k, v in areas_km2.items()})
        self.geometry = types.SimpleNamespace(make_valid=lambda: "valid")

    def __setitem__(self, key, value):
        pass


def official_areas(build_environment, monkeypatch, areas: dict):
    def fake_fetch(url, path):
        path.write_text("OMRÅDE;INDHOLD\n" + "".join(f"{k};{v}\n" for k, v in areas.items()), encoding="utf-8")
        return path

    monkeypatch.setattr(build_environment, "fetch", fake_fetch)


OFFICIAL = {"101": 100.0, "147": 200.0, "151": 300.0, "153": 400.0}


@pytest.mark.parametrize("fault, factors, official, ok", [
    ("outlines within half a percent", [1.005, 1.004, 1.005, 1.003], OFFICIAL, True),
    ("a lake-rich municipality 9% larger", [1.0, 1.0, 1.09, 1.0], OFFICIAL, True),
    ("an outline that has lost 2% (below -1%)", [1.0, 0.98, 1.0, 1.0], OFFICIAL, False),
    ("an outline 11% larger (above +10%)", [1.0, 1.0, 1.11, 1.0], OFFICIAL, False),
    ("a median 2% off", [1.02, 1.02, 1.02, 1.02], OFFICIAL, False),
    ("an outline with no official area", [1.0, 1.0, 1.0, 1.0], {"101": 100.0, "147": 200.0, "151": 300.0}, False),
])
def test_environment_outlines_are_held_against_the_official_areas(build_environment, monkeypatch, tmp_path,
                                                                   fault, factors, official, ok):
    import pandas as pd
    towns = pd.DataFrame({"area_name": ["A", "B", "C", "D"]}, index=list(OFFICIAL))
    official_areas(build_environment, monkeypatch, official)
    outlines = Outlines({k: v * f for (k, v), f in zip(OFFICIAL.items(), factors)})
    monkeypatch.setattr(build_environment, "boundaries", lambda work: outlines)
    if ok:
        assert build_environment.checked_outlines(tmp_path, towns) is outlines
    else:
        with pytest.raises(SystemExit):  # the guard at build_environment.py lines 169-170
            build_environment.checked_outlines(tmp_path, towns)


# --- the builder tests must run where they gate publishing --------------------------------------------

def test_a_missing_builder_package_fails_where_the_tests_gate_publishing(monkeypatch):
    """The job and the push hook demand shapely and openpyxl: without them the suite fails, not skips."""
    monkeypatch.setenv("HOUSING_REQUIRE_BUILDER_DEPS", "1")
    with pytest.raises(pytest.fail.Exception, match="no_such_builder_package"):
        need("no_such_builder_package")


def test_a_developer_without_the_builder_packages_still_gets_a_skip(monkeypatch):
    monkeypatch.delenv("HOUSING_REQUIRE_BUILDER_DEPS", raising=False)
    with pytest.raises(pytest.skip.Exception):
        need("no_such_builder_package")


def test_the_job_and_the_push_hook_install_the_builder_group_and_demand_it():
    """Planted fault (17 Dec 2026): both ran the suite without shapely and openpyxl, so 54 tests skipped."""
    for name in ("scripts/refresh_job.sh", ".githooks/pre-push"):
        text = (REPO / name).read_text(encoding="utf-8")
        assert "export HOUSING_REQUIRE_BUILDER_DEPS=1" in text, name
        assert re.search(r"uv (run|sync)[^\n]*--group builders", text), name
    project = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r"^builders = \[", project, re.M)
    assert "shapely" not in project.split("[dependency-groups]")[1].split("builders")[0]  # only the builders group has it
