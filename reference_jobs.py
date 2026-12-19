"""Rebuild the reference tables that no publisher delivers as a table, on their own rhythm.

    uv run python reference_jobs.py                  # what is due and why; changes nothing
    uv run python reference_jobs.py --run --here     # build the first due source; exit 10 = ready to publish
    uv run python reference_jobs.py --run --here --only distances --force --accept-reference-rebuild
    uv run python reference_jobs.py --settle failed "the tests failed"
    uv run python reference_jobs.py --hold-committed # what the pre-push hook runs: changed reference and map files against origin/main

The statistical tables are fetched by ``pipeline.py``. Five more sources are built from open data
that no publisher offers as a table: the day-care and school distances (OpenStreetMap and
Overture Maps), DMI's Climate Atlas, the railway map and the forest, heath, lake and beach maps
(both read from OpenStreetMap through Overpass). ``scripts/refresh_job.sh`` calls this after the statistical
refresh, so the same launchd job, lock, log, tests and push serve them, and no runner minutes are used.

For each source (see ``UNITS``): the held figures carry the date they were made (a ``*_source.json``
file). A source is due when a cheap question to its publisher finds a newer release that is worth a
rebuild, or when the held figures reach their cadence. A due source is built by its own script and
checked before anything is kept:

1. the checkout must have no uncommitted change under ``data`` (a generator never overwrites unseen work);
2. the build runs with a time limit, in its own process group, and every file it makes is held against
   the published one: a vanished file, a lost column, under 60% of the rows, an older date is *broken*
   and never accepted; a table that merely has fewer rows is *needs you* and waits for a person
   (``--accept-reference-rebuild``);
3. ``pipeline.py --offline`` rebuilds the gold tables from it, which runs ``reference.py``'s guards;
4. on any fault every file under ``data`` is put back byte for byte, so a rebuild is published whole
   or not at all, and the date stamp only moves with the rest.

One source is built per call, so that each is one commit. After a failure the source is not tried again
for ``retry`` days; a source waiting for a person is not tried again until a newer release appears.
What happened is written to a small state file outside the repository, which
``scripts/health_check.py`` reads, so a standing fault is named once a day until it is cleared.
"""

import argparse
import dataclasses as dc
import datetime as dt
import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pandas as pd

import extract
import reference

REPO = Path(__file__).resolve().parent
STATE_FILE = Path(os.environ.get(
    "HOUSING_REFERENCE_STATE", Path.home() / "Library/Application Support/danish_housing/reference_state.json"))
CACHE = Path(os.environ.get("HOUSING_CACHE", Path.home() / "Library/Caches/danish_housing"))
AGENT = {"User-Agent": "danish-housing-prices-refresh/1.0"}
WORLD = ("data/reference", "data/geo", "data/gold", "data/silver")  # everything a rebuild may touch
MIN_ROWS = 0.6  # under this share of the published rows or features a build is broken, whatever the reason
JSON_SMALLER = 0.9  # a map file under this share of the published one needs a person
MIN_FREE_GB = 3
CHANGED, FAILED, NEEDS_YOU = 10, 1, 2
PBF = "https://download.geofabrik.de/europe/denmark-latest.osm.pbf"  # answers 301 and 307 to the dated file
GEOFABRIK_STATE = "https://download.geofabrik.de/europe/denmark-updates/state.txt"
OVERTURE_CATALOG = "https://stac.overturemaps.org/catalog.json"
ZENODO_LATEST = "https://zenodo.org/api/records/17491764/versions/latest"
ATLAS_FILE = re.compile(r"Klimaatlas_(v\d{4}[a-z])_All-indicators\.xlsx$")
RELEASE = re.compile(r"^\d{4}-\d\d-\d\d\.\d+$")


class Broken(Exception):
    """The build is faulty: repair it. No key accepts this."""


class NeedsYou(Exception):
    """The build may be meant (fewer rows, a table that moved far): a person decides."""


class Failed(Exception):
    """A step failed or ran out of time."""


class Dirty(Exception):
    """The checkout holds uncommitted work under data; nothing was changed."""


def log(message: str) -> None:
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {message}", flush=True)


# --- the network ------------------------------------------------------------------------------

class Net:
    """Small, patient requests; a download is written whole or not at all."""

    def get(self, url: str, timeout: int = 30) -> bytes:
        for attempt, pause in enumerate((0, 5, 25)):
            time.sleep(pause)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout,
                                            context=extract.trusted()) as answer:
                    return answer.read()
            except urllib.error.HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")

    def download(self, url: str, dest: Path, fresh_days: int = 3) -> Path:
        """Fetch ``url`` to ``dest`` (kept if it is under ``fresh_days`` old); a short file is refused."""
        if dest.exists() and time.time() - dest.stat().st_mtime < fresh_days * 86400:
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(dest.parent).free / 1e9
        if free < MIN_FREE_GB:
            raise Failed(f"only {free:.1f} GB free on the disk; {MIN_FREE_GB} GB are needed to download {dest.name}")
        part = dest.with_name(dest.name + ".part")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=120,
                                            context=extract.trusted()) as answer, \
                    part.open("wb") as out:
                expected = int(answer.headers.get("Content-Length") or 0)
                shutil.copyfileobj(answer, out, 1 << 20)
            if not part.stat().st_size or (expected and part.stat().st_size != expected):
                raise Failed(f"{dest.name} is incomplete: {part.stat().st_size} of {expected} bytes")
            os.replace(part, dest)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as error:
            raise Failed(f"could not download {dest.name}: {error}") from error
        finally:
            part.unlink(missing_ok=True)
        return dest


# --- what a publisher says is newest -------------------------------------------------------------

@dc.dataclass
class Probe:
    label: str      # the newest release found
    newer: bool     # a release that is worth a rebuild by itself
    note: str
    data: dict = dc.field(default_factory=dict)


def probe_distances(net, root: Path) -> Probe:
    """Geofabrik's state file (a few lines) and Overture's catalogue (the name of its latest release)."""
    state = net.get(GEOFABRIK_STATE).decode("utf-8", "replace")
    found = re.search(r"^timestamp=(\S+)", state, re.M)
    release = json.loads(net.get(OVERTURE_CATALOG)).get("latest", "")
    if not found or not RELEASE.match(release):
        raise ValueError("the Geofabrik state file or the Overture catalogue has changed shape")
    stamp = found.group(1).replace("\\", "")
    # Neither alone is a reason: the map changes by the minute and Overture releases every four
    # weeks. The yearly cadence decides; the newest Overture release is read when it builds.
    return Probe(release, False, f"OpenStreetMap extract of {stamp}, Overture release {release}",
                 {"release": release, "osm": stamp})


def probe_outlook(net, root: Path) -> Probe:
    """Zenodo's record of the Climate Atlas: the newest version and where its spreadsheet is."""
    held = json.loads((root / "data/reference/outlook_source.json").read_text(encoding="utf-8")).get("version", "")
    record = json.loads(net.get(ZENODO_LATEST))
    for item in record["files"]:
        match = ATLAS_FILE.search(item["key"])
        if match:
            version = match.group(1)
            return Probe(version, version > held, f"Climate Atlas {version} (held {held})",
                         {"file": item["key"], "url": item["links"]["self"], "version": version})
    raise ValueError("the newest Zenodo record has no All-indicators spreadsheet")


# --- what to run -------------------------------------------------------------------------------

@dc.dataclass
class Ctx:
    root: Path
    cache: Path
    net: object
    today: dt.date
    run: Callable[[list[str], int], str]
    offline: list[str]


UV = ["uv", "run"]


def steps_distances(ctx: Ctx, probe: Probe | None) -> list[list[str]]:
    source = ctx.root / "data/reference/overture_source.json"
    release = (probe.data["release"] if probe else json.loads(source.read_text(encoding="utf-8"))["release"])
    pbf = ctx.net.download(PBF, ctx.cache / "denmark.osm.pbf")
    return [
        [*UV, "--with", "duckdb", "python", "scripts/fetch_overture.py", "--release", release],
        [*UV, "--with", "osmium", "--with", "pyproj", "--with", "scipy", "--with", "shapely",
         "--with", "pandas", "python", "scripts/build_distances.py", str(pbf)],
    ]


def steps_outlook(ctx: Ctx, probe: Probe | None) -> list[list[str]]:
    if probe is None:
        raise Failed("Zenodo could not be asked, so the newest spreadsheet is not known; "
                     "download it by hand and run scripts/build_outlook.py (see the readme)")
    sheet = ctx.net.download(probe.data["url"], ctx.cache / probe.data["file"], fresh_days=30)
    return [[*UV, "--no-project", "--with", "openpyxl", "python", "-I", "scripts/build_outlook.py", str(sheet)]]


def steps_overpass(script: str) -> Callable[[Ctx, Probe | None], list[list[str]]]:
    def steps(ctx: Ctx, probe: Probe | None) -> list[list[str]]:
        # The saved answers of the Overpass service stay in the cache until the build has worked, so a
        # run that is stopped half way (a busy service, a sleeping Mac) goes on where it was.
        return [[*UV, "--with", "shapely", "python", f"scripts/{script}.py", str(ctx.cache / script)]]
    return steps


# Sources in ``checks.MANUAL`` that no unit rebuilds, because a person has to: the map layers need
# geopandas and the publishers' map servers, and the build scripts name each layer by its year, so a
# new year's layer has to be found and its name changed first (see "Upkeep once a year" in the readme).
BY_HAND = ("Environment layers", "Climate TRACE emissions")


@dc.dataclass(frozen=True)
class Unit:
    key: str
    title: str
    manual: tuple[str, ...]      # names in checks.MANUAL that this unit keeps current
    stamp: tuple[str, str]       # (file in data/reference, field): when the held figures were made
    script: str                  # the builder, which a checkout may not have yet
    cadence: int                 # days: rebuild when the held figures are this old
    limit: int                   # seconds the whole build may take
    retry: int                   # days to wait after a failed build
    outputs: tuple[str, ...]     # what a build writes; a trailing slash means every file in the folder
    steps: Callable[[Ctx, Probe | None], list[list[str]]]
    probe: Callable | None = None
    probe_every: int = 7         # days between questions to the publisher
    cache: tuple[str, ...] = ()  # kept while a build is incomplete, removed when it has worked


UNITS = (
    Unit("outlook", "DMI Climate Atlas", ("DMI Climate Atlas",), ("outlook_source.json", "retrieved"),
         "scripts/build_outlook.py", 380, 900, 3,
         ("data/reference/climate_outlook.csv", "data/reference/outlook_source.json"),
         steps_outlook, probe_outlook, 7, ("*.xlsx",)),
    Unit("transport", "OpenStreetMap railway network", ("OpenStreetMap railway network",),
         ("transport_source.json", "built"), "scripts/build_transport.py", 80, 3600, 3,
         ("data/geo/transport.json", "data/reference/transport_source.json"),
         steps_overpass("build_transport"), None, 0, ("build_transport",)),
    Unit("green", "OpenStreetMap forest, heath, lakes and beaches", ("OpenStreetMap forest and beaches",),
         ("green_source.json", "built"), "scripts/build_green.py", 335, 7200, 3,
         ("data/geo/green/", "data/reference/green_shares.csv", "data/reference/green_source.json"),
         steps_overpass("build_green"), None, 0, ("build_green",)),
    Unit("distances", "OpenStreetMap extract and Overture places",
         ("OpenStreetMap extract", "Overture Maps release"), ("distances_source.json", "extract_timestamp"),
         "scripts/build_distances.py", 335, 5400, 3,
         ("data/reference/care_sites.csv", "data/reference/distances_postcode.csv",
          "data/reference/distances.csv", "data/reference/distances_coverage.csv",
          "data/reference/distances_source.json", "data/reference/overture_daycare.csv",
          "data/reference/overture_source.json"),
         steps_distances, probe_distances, 7, ("denmark.osm.pbf",)),
)


# --- state --------------------------------------------------------------------------------------

def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(part, path)


def held_stamp(root: Path, unit: Unit) -> str | None:
    file, field = unit.stamp
    path = root / "data/reference" / file
    return json.loads(path.read_text(encoding="utf-8")).get(field) if path.exists() else None


def age_in_days(stamp: str, today: dt.date) -> int:
    return (today - dt.date.fromisoformat(stamp[:10])).days


@dc.dataclass
class Plan:
    action: str   # current | build | wait | blocked | absent
    reason: str


def plan(unit: Unit, root: Path, state: dict, today: dt.date, probe: Probe | None, force: bool = False) -> Plan:
    """Whether a source is to be built now, and why: the whole decision, with no side effects."""
    if not (root / unit.script).exists():
        return Plan("absent", f"{unit.script} is not in this checkout")
    stamp = held_stamp(root, unit)
    mine = state.get(unit.key, {})
    why = []
    if stamp is None:
        why.append("nothing is published yet")
    else:
        age = age_in_days(stamp, today)
        if age >= unit.cadence:
            why.append(f"the held figures are {age} days old (cadence {unit.cadence})")
    if probe and probe.newer:
        why.append(f"{probe.note}: a newer release")
    if not why:
        return Plan("current", "up to date" + (f" ({probe.note})" if probe else ""))
    reason = "; ".join(why)
    if force:
        return Plan("build", reason + " (forced)")
    seen = f"{stamp}|{probe.label if probe else ''}"
    if mine.get("status") == "blocked" and mine.get("blocked_for") == seen:
        return Plan("blocked", f"waiting for a person: {mine.get('reason', '')}")
    if mine.get("status") == "failed" and mine.get("last_attempt"):
        wait = age_in_days(mine["last_attempt"], today)
        if wait < unit.retry:
            return Plan("wait", f"failed {wait} day(s) ago, tried again after {unit.retry}: {mine.get('reason', '')}")
    return Plan("build", reason)


# --- the transaction ----------------------------------------------------------------------------

def snapshot(root: Path) -> dict[str, bytes]:
    held = {}
    for folder in WORLD:
        base = root / folder
        if base.exists():
            held |= {str(p.relative_to(root)): p.read_bytes() for p in base.rglob("*") if p.is_file()}
    return held


def restore(root: Path, before: dict[str, bytes]) -> None:
    """Put every file under ``data`` back as it was, and remove what the build added."""
    now = snapshot(root)
    for name in set(now) - set(before):
        (root / name).unlink()
    for name, content in before.items():
        if now.get(name) != content:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(content)
    for folder in WORLD:
        for directory in sorted((root / folder).rglob("*"), reverse=True) if (root / folder).exists() else []:
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()


def check_clean(root: Path) -> None:
    if not (root / ".git").exists():
        return
    # Not the caller's GIT_DIR or GIT_INDEX_FILE (a git hook sets them): this asks about root's own repository.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    out = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--", *WORLD],
                         capture_output=True, text=True, check=False, env=env).stdout.strip()
    if out:
        raise Dirty("uncommitted changes under data: " + "; ".join(out.splitlines()[:3]))


def expand(names: tuple[str, ...], files) -> list[str]:
    return sorted(f for f in files if any(f == n or (n.endswith("/") and f.startswith(n)) for n in names))


def hold(unit: Unit, before: dict[str, bytes], after: dict[str, bytes], accepted: bool = False,
         today: dt.date | None = None, ask: str = "run again by hand with --accept-reference-rebuild") -> list[str]:
    """Hold a rebuilt set of files against the published one; raise ``Broken`` or ``NeedsYou``."""
    notes, smaller = [], []
    for name in expand(unit.outputs, before):
        if name not in after:
            raise Broken(f"{name} vanished from the build")
        if name.endswith(".csv"):
            try:
                old = pd.read_csv(BytesIO(before[name]), dtype=str)
                new = pd.read_csv(BytesIO(after[name]), dtype=str)
            except pd.errors.EmptyDataError:
                raise Broken(f"{name} is empty") from None
            lost = sorted(set(old.columns) - set(new.columns))
            if lost:
                raise Broken(f"{name} has lost the column {', '.join(lost)}")
            if len(new) < MIN_ROWS * len(old):
                raise Broken(f"{name} has {len(new):,} rows, under {MIN_ROWS:.0%} of the {len(old):,} published")
            if len(new) < len(old):
                smaller.append(f"{name} has {len(new):,} rows, fewer than the {len(old):,} published")
            notes.append(f"{name}: {len(old):,} -> {len(new):,} rows")
            if name in reference.FIGURES:
                reasons, asks = reference.figures(reference.FIGURES[name], old, new, today or dt.date.today())
                if reasons:
                    raise Broken("; ".join(reasons))
                smaller += asks
        elif name.endswith(".json"):
            old, new = json.loads(before[name]), json.loads(after[name])
            if isinstance(old, dict) and isinstance(new, dict):
                lost = sorted(set(old) - set(new))
                if lost:
                    raise Broken(f"{name} has lost the key {', '.join(lost)}")
            count = (lambda d: len(d["features"]) if isinstance(d, dict) and "features" in d else None)
            if count(old) and count(new) is not None:
                share, what = count(new) / count(old), f"{count(old):,} -> {count(new):,} features"
            else:
                share, what = len(after[name]) / max(len(before[name]), 1), f"{len(before[name]):,} -> {len(after[name]):,} bytes"
            if share < MIN_ROWS:
                raise Broken(f"{name} is {share:.0%} of the published file ({what})")
            if share < JSON_SMALLER:
                smaller.append(f"{name} is {share:.0%} of the published file ({what})")
            notes.append(f"{name}: {what}")
    file, field = unit.stamp
    path = f"data/reference/{file}"
    if path in before and path in after:
        old = json.loads(before[path]).get(field, "")
        new = json.loads(after[path]).get(field, "")
        if not new or new < old:
            raise Broken(f"{file} says {field} {new or 'nothing'}, older than the published {old}")
    if smaller and not accepted:
        raise NeedsYou("; ".join(smaller) + f". If that is meant, {ask}")
    return notes


def hold_committed(root: Path, base: str = "origin/main", today: dt.date | None = None,
                   accepted: bool = False) -> list[str]:
    """Hold every reference and map file that differs from ``base`` against the file in ``base``.

    This is the check for what is built by hand (``environment.csv`` and the 98 nature maps have no
    unit) and the last check before a push: a faulty rebuild that was committed without the readme's
    ``pipeline.py --offline`` step is refused here, not found at the next release. ``accepted`` is
    ``HOUSING_ACCEPT_REFERENCE=1``, a person's word that a smaller table is meant; a table on another
    scale or a vanished map is never accepted. A ``base`` that does not exist holds nothing.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False, env=env)

    if git("rev-parse", "--verify", "-q", f"{base}^{{commit}}").returncode:
        return []
    names = git("ls-tree", "-r", "--name-only", base, "--", "data/reference", "data/geo").stdout.decode().split("\n")
    before, after = {}, {}
    for name in (n for n in names if n.endswith((".csv", ".json", ".geojson"))):
        old = git("show", f"{base}:{name}").stdout
        path = root / name
        new = path.read_bytes() if path.exists() else None
        if new is None or new != old:  # a file that is the same is held by an earlier push
            before[name] = old
            if new is not None:
                after[name] = new
    if not before:
        return []
    unit = dc.replace(UNITS[0], outputs=tuple(before), stamp=("-", "-"))
    return hold(unit, before, after, accepted, today, ask="push again with HOUSING_ACCEPT_REFERENCE=1 in front of git push")


def command(argv: list[str], root: Path, limit: float) -> str:
    """Run one step in its own process group, so that a step that runs out of time leaves nothing behind."""
    process = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               start_new_session=True)
    try:
        out, _ = process.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise Failed(f"{Path(argv[-1]).name} ran out of time") from None
    lines = [line for line in out.splitlines() if line.strip()]
    for line in lines[-6:]:
        print(f"    {line}", flush=True)
    if process.returncode:
        raise Failed(re.sub(r"^\[[^]]*\] ", "", lines[-1]) if lines else f"{argv[-1]} exited {process.returncode}")
    return out


def build(unit: Unit, ctx: Ctx, probe: Probe | None, accepted: bool = False) -> list[str]:
    """Build one source in the checkout. On any fault the files are put back and the fault is raised."""
    check_clean(ctx.root)
    before = snapshot(ctx.root)
    began = time.monotonic()
    try:
        for argv in unit.steps(ctx, probe):
            log(f"  running {' '.join(argv[-2:])}")
            ctx.run(argv, max(1.0, unit.limit - (time.monotonic() - began)))
        after = snapshot(ctx.root)
        notes = hold(unit, before, after, accepted)
        flags = ["--accept-reference-rebuild"] if accepted else []
        try:
            ctx.run([*ctx.offline, *flags], 1200)
        except Failed as error:
            if "--accept-" in str(error):
                raise NeedsYou(str(error)) from error
            raise
        return notes
    except BaseException:
        restore(ctx.root, before)
        raise


def prune_cache(cache: Path, days: int = 14) -> None:
    """Leftovers of builds that were never finished go after two weeks."""
    if cache.exists():
        for item in cache.iterdir():
            if time.time() - item.stat().st_mtime > days * 86400:
                shutil.rmtree(item) if item.is_dir() else item.unlink()


def clear_cache(unit: Unit, cache: Path) -> None:
    for pattern in unit.cache:
        for item in cache.glob(pattern):
            shutil.rmtree(item) if item.is_dir() else item.unlink(missing_ok=True)


# --- the run ------------------------------------------------------------------------------------

def asked(unit: Unit, ctx: Ctx, mine: dict, force: bool) -> tuple[Probe | None, str]:
    """Ask the publisher if it is time to; a failed question is noted and never stops a build."""
    if not unit.probe:
        return None, ""
    last = mine.get("last_probe")
    if not force and last and age_in_days(last, ctx.today) < unit.probe_every and mine.get("probe"):
        p = mine["probe"]
        return Probe(**p), "asked"
    try:
        probe = unit.probe(ctx.net, ctx.root)
    except Exception as error:  # noqa: BLE001  any answer that cannot be read is the same: not known
        mine["probe_error"] = f"{type(error).__name__}: {error}"
        mine.setdefault("probe_failed_since", ctx.today.isoformat())
        mine["last_probe"] = ctx.today.isoformat()
        mine.pop("probe", None)
        return None, f"could not ask the publisher ({mine['probe_error']})"
    mine.pop("probe_error", None)
    mine.pop("probe_failed_since", None)
    mine["last_probe"] = ctx.today.isoformat()
    mine["probe"] = dc.asdict(probe)
    return probe, "asked"


def run(ctx: Ctx, state_path: Path, units=UNITS, only: str | None = None, force: bool = False,
        accepted: bool = False, dry: bool = False) -> int:
    """Look at every source; build the first that is due. Returns an exit code (see ``CHANGED``)."""
    state = load_state(state_path)
    prune_cache(ctx.cache)
    code = 0
    try:
        for unit in units:
            if only and unit.key != only:
                continue
            mine = state.setdefault(unit.key, {})
            probe, said = asked(unit, ctx, mine, force)
            decision = plan(unit, ctx.root, state, ctx.today, probe, force)
            log(f"{unit.key}: {decision.action}: {decision.reason}" + (f" [{said}]" if said != "asked" and said else ""))
            if decision.action != "build" or dry:
                continue
            mine["last_attempt"] = ctx.today.isoformat()
            try:
                notes = build(unit, ctx, probe, accepted)
            except Dirty as error:
                log(f"failed: {unit.title} was not built: {error}")
                code = FAILED
                break
            except NeedsYou as error:
                mine.update(status="blocked", reason=str(error), blocked_for=f"{held_stamp(ctx.root, unit)}|{probe.label if probe else ''}")
                log(f"needs you: {unit.title} was rebuilt but not published, the published data are unchanged: {error}")
                code = NEEDS_YOU
                break
            except (Broken, Failed) as error:
                mine.update(status="failed", reason=str(error))
                log(f"failed: {unit.title} was not published, the published data are unchanged: {error}")
                code = FAILED
                break
            clear_cache(unit, ctx.cache)
            mine.update(status="ok", reason="", published=ctx.today.isoformat())
            mine.pop("blocked_for", None)
            for note in notes:
                log(f"  {note}")
            log(f"rebuilt: {unit.title}; ready to test and publish")
            code = CHANGED
            break
    finally:
        if not dry:
            save_state(state_path, state)
    return code


def settle(state_path: Path, today: dt.date, reason: str, units=UNITS) -> int:
    """The tests or the push failed after a rebuild: the source counts as failed, so it backs off."""
    state = load_state(state_path)
    ready = [u.key for u in units if state.get(u.key, {}).get("status") == "ok"
             and state[u.key].get("published") == today.isoformat()]
    for key in ready:
        state[key].update(status="failed", reason=reason, last_attempt=today.isoformat())
        state[key].pop("published", None)
    save_state(state_path, state)
    return 0


def problems(state: dict, today: dt.date, units=UNITS) -> list[str]:
    """What the health check says about the rebuilds: each a sentence that names the cause."""
    found = []
    for unit in units:
        mine = state.get(unit.key, {})
        if mine.get("status") in ("failed", "blocked"):
            since = mine.get("last_attempt", "")
            found.append(f"{unit.title} was not rebuilt ({since}): {mine.get('reason', 'no reason recorded')}")
        started = mine.get("probe_failed_since")
        if started and age_in_days(started, today) > 120:
            found.append(f"{unit.title}: the publisher has not been reachable since {started} "
                         f"({mine.get('probe_error', '')})")
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--run", action="store_true", help="build the first source that is due")
    parser.add_argument("--here", action="store_true", help="allow --run outside .worktrees/refresh_job")
    parser.add_argument("--only", choices=[u.key for u in UNITS])
    parser.add_argument("--force", action="store_true", help="build although nothing is due or it backs off")
    parser.add_argument("--accept-reference-rebuild", action="store_true", dest="accepted")
    parser.add_argument("--settle", nargs="+", metavar=("failed", "REASON"), help="record that publishing failed")
    parser.add_argument("--hold-committed", nargs="?", const="origin/main", metavar="BASE",
                        help="hold the reference and map files in the working tree against BASE (default origin/main)")
    parser.add_argument("--root", type=Path, default=REPO)
    parser.add_argument("--state", type=Path, default=STATE_FILE)
    options = parser.parse_args(argv)
    today = dt.date.today()
    if options.hold_committed:
        try:
            notes = hold_committed(options.root, options.hold_committed, today,
                                   os.environ.get("HOUSING_ACCEPT_REFERENCE") == "1")
        except (Broken, NeedsYou) as fault:
            print(f"push refused: {fault}", file=sys.stderr)
            return FAILED
        print(f"reference files held against {options.hold_committed}: {len(notes)} changed, none refused")
        return 0
    if options.settle:
        return settle(options.state, today, " ".join(options.settle[1:]) or "publishing failed")
    if options.run and not (options.here or options.root.name == "refresh_job"):
        print("--run changes files under data: use it in .worktrees/refresh_job, or add --here", file=sys.stderr)
        return FAILED
    ctx = Ctx(options.root, CACHE, Net(), today, lambda argv, limit: command(argv, options.root, limit),
              [*UV, "python", "pipeline.py", "--offline"])
    return run(ctx, options.state, only=options.only, force=options.force, accepted=options.accepted,
               dry=not options.run)


if __name__ == "__main__":
    sys.exit(main())
