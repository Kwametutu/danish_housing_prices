"""The rebuilds of the hand-built sources: due when they should be, published whole or not at all.

Every guard here has been seen to refuse a planted fault: a build that is short, has lost a column,
is older, has lost a file, writes half its files, hangs, or is refused by the gold tables' own guards
leaves every file under ``data`` byte for byte as it was, and the date stamp with it.
"""

import dataclasses as dc
import datetime as dt
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import checks
import reference_jobs as rj

REPO = Path(__file__).resolve().parent.parent
TODAY = dt.date(2026, 12, 16)

BUILDER = r'''
import json, os, sys, time
mode = sys.argv[1]
open("calls.txt", "a").write(mode + "\n")
rows, features, built, columns = 12, 12, "2026-12-16", "a,b"
if mode == "short": rows = 5
if mode == "fewer": rows = 8
if mode == "nocol": columns = "a"
if mode == "older": built = "2026-09-01"
if mode == "thin": features = 5
if mode == "thinner": features = 8
csv = columns + "\n" + "\n".join(",".join(["x"] * len(columns.split(","))) for _ in range(rows)) + "\n"
if mode == "empty": csv = ""
open("data/reference/x.csv", "w").write(csv)
if mode == "half": sys.exit(3)
if mode == "hang":
    open("pid.txt", "w").write(str(os.getpid()))
    time.sleep(120)
if mode == "vanish":
    os.remove("data/geo/x.json")
else:
    json.dump({"type": "FeatureCollection", "features": [{"n": i} for i in range(features)]},
              open("data/geo/x.json", "w"))
json.dump({"built": built}, open("data/reference/x_source.json", "w"))
'''
OFFLINE = r'''
import sys
open("data/gold/g.csv", "w").write("new\n")
mode = sys.argv[1]
if mode == "refuse":
    print("[2026-12-16 08:00:00] failed: refused, rows moved far. If meant, run again with --accept-reference-rebuild")
    sys.exit(1)
if mode == "crash":
    print("Traceback: boom")
    sys.exit(1)
'''


# A git hook (the pre-push suite) sets GIT_DIR and the like: the small repositories here are their own.
def clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


class FakeNet:
    def __init__(self, answers=None):
        self.answers, self.asked = answers or {}, []

    def get(self, url, timeout=30):
        self.asked.append(url)
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()


def digest(root: Path) -> str:
    """One checksum of every file under data and of the builder's call log."""
    found = hashlib.sha256()
    for name, content in sorted(rj.snapshot(root).items()):
        found.update(name.encode() + content)
    return found.hexdigest()


class World:
    """A small repository: one source, a gold table, a builder that can be told how to go wrong."""

    def __init__(self, root: Path):
        self.root, self.mode, self.offline_mode = root, "ok", "ok"
        for folder in ("data/reference", "data/geo", "data/gold", "scripts"):
            (root / folder).mkdir(parents=True)
        (root / "data/reference/x.csv").write_text("a,b\n" + "x,x\n" * 10)
        (root / "data/reference/x_source.json").write_text(json.dumps({"built": "2026-10-01"}))
        (root / "data/geo/x.json").write_text(json.dumps({"features": [{"n": i} for i in range(10)]}))
        (root / "data/gold/g.csv").write_text("old\n")
        (root / "scripts/build_x.py").write_text(BUILDER)
        (root / "scripts/offline.py").write_text(OFFLINE)
        (root / ".gitignore").write_text("calls.txt\npid.txt\n!*.csv\n")  # a global ignore of *.csv would hide the tables
        env = {**clean_env(), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        for argv in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "published"]):
            subprocess.run(["git", "-C", str(root), *argv], check=True, env=env, capture_output=True)
        self.unit = rj.Unit(
            "x", "The X source", ("X source",), ("x_source.json", "built"), "scripts/build_x.py",
            30, 20, 3, ("data/reference/x.csv", "data/reference/x_source.json", "data/geo/x.json"),
            lambda ctx, probe: [[sys.executable, "scripts/build_x.py", self.mode]])
        self.state = root / "state/reference_state.json"
        self.net = FakeNet()

    def ctx(self, today=TODAY):
        return rj.Ctx(self.root, self.root / "cache", self.net, today,
                      lambda argv, limit: rj.command(argv, self.root, limit),
                      [sys.executable, "scripts/offline.py", self.offline_mode])

    def run(self, today=TODAY, **options):
        return rj.run(self.ctx(today), self.state, units=(self.unit,), **options)

    def calls(self) -> int:
        path = self.root / "calls.txt"
        return len(path.read_text().split()) if path.exists() else 0

    def status(self) -> dict:
        return rj.load_state(self.state)["x"]


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# --- when a source is due --------------------------------------------------------------------------

def test_a_source_that_is_young_is_left_alone(world):
    before = digest(world.root)
    assert world.run(today=dt.date(2026, 10, 20)) == 0
    assert world.calls() == 0 and digest(world.root) == before


def test_a_source_at_its_cadence_is_built_once_and_the_second_run_does_nothing(world):
    assert world.run() == rj.CHANGED
    assert json.loads((world.root / "data/reference/x_source.json").read_text())["built"] == "2026-12-16"
    assert len((world.root / "data/reference/x.csv").read_text().splitlines()) == 13
    assert (world.root / "data/gold/g.csv").read_text() == "new\n"
    # published by hand here: the checkout is clean again, and nothing is due
    subprocess.run(["git", "-C", str(world.root), "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qam", "d"],
                   check=True, env=clean_env())
    after = digest(world.root)
    assert world.run() == 0 and world.calls() == 1 and digest(world.root) == after


def test_one_source_is_built_per_call_so_that_each_is_one_commit(world):
    second = dc.replace(world.unit, key="y", manual=("Y",))
    ctx = world.ctx()
    assert rj.run(ctx, world.state, units=(world.unit, second)) == rj.CHANGED
    assert world.calls() == 1  # the second waits for the next call, after the first is committed


def test_a_source_whose_builder_is_not_in_the_checkout_is_skipped_not_failed(world):
    (world.root / "scripts/build_x.py").unlink()
    subprocess.run(["git", "-C", str(world.root), "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qam", "d"],
                   check=True, env=clean_env())
    assert world.run() == 0 and world.calls() == 0


def test_a_new_release_is_a_reason_even_for_a_young_source(world):
    unit = dc.replace(world.unit, probe=lambda net, root: rj.Probe("v2", True, "version v2", {}))
    ctx = world.ctx(dt.date(2026, 10, 20))
    assert rj.run(ctx, world.state, units=(unit,)) == rj.CHANGED


def test_a_question_that_cannot_be_answered_never_stops_a_build_and_is_remembered(world):
    def probe(net, root):
        raise OSError("403 Forbidden")
    unit = dc.replace(world.unit, probe=probe)
    assert rj.run(world.ctx(), world.state, units=(unit,)) == rj.CHANGED
    mine = world.status()
    assert "403" in mine["probe_error"] and mine["probe_failed_since"] == "2026-12-16"


def test_the_publisher_is_asked_at_most_once_in_its_interval(world):
    asked = []
    def probe(net, root):
        asked.append(1)
        return rj.Probe("v1", False, "v1", {})
    unit = dc.replace(world.unit, probe=probe, probe_every=7)
    for day in (16, 17, 18, 22, 23):
        rj.run(world.ctx(dt.date(2026, 10, 1) + dt.timedelta(days=day)), world.state, units=(unit,))
    assert len(asked) == 2


# --- planted faults: nothing is published, everything is put back -----------------------------------

@pytest.mark.parametrize("mode, cause", [
    ("short", "under 60%"), ("nocol", "lost the column b"), ("older", "older than the published"),
    ("vanish", "vanished"), ("empty", "is empty"), ("thin", "of the published file"),
    ("half", "exited 3"),
])
def test_a_faulty_build_publishes_nothing_and_leaves_every_file_as_it_was(world, mode, cause):
    before = digest(world.root)
    world.mode = mode
    assert world.run() == rj.FAILED
    assert digest(world.root) == before, "files under data are put back, byte for byte"
    mine = world.status()
    assert mine["status"] == "failed" and cause in mine["reason"], mine


@pytest.mark.parametrize("mode", ["fewer", "thinner"])
def test_a_smaller_table_waits_for_a_person_and_is_not_tried_again_unasked(world, mode):
    before = digest(world.root)
    world.mode = mode
    assert world.run() == rj.NEEDS_YOU
    assert digest(world.root) == before
    assert world.status()["status"] == "blocked" and "--accept-reference-rebuild" in world.status()["reason"]
    assert world.run(today=TODAY + dt.timedelta(days=10)) == 0 and world.calls() == 1, "no second build"
    world.mode = "ok"
    assert world.run(today=TODAY + dt.timedelta(days=10), accepted=True, force=True) == rj.CHANGED


def test_a_person_who_accepts_publishes_the_smaller_table(world):
    world.mode = "fewer"
    assert world.run(accepted=True) == rj.CHANGED
    assert len((world.root / "data/reference/x.csv").read_text().splitlines()) == 9


def test_a_gold_guard_that_refuses_puts_everything_back_including_gold(world):
    before = digest(world.root)
    world.offline_mode = "refuse"
    assert world.run() == rj.NEEDS_YOU
    assert digest(world.root) == before and (world.root / "data/gold/g.csv").read_text() == "old\n"
    world.offline_mode = "crash"
    assert world.run(force=True) == rj.FAILED
    assert digest(world.root) == before and "boom" in world.status()["reason"]


def test_a_build_that_hangs_is_killed_with_its_children_and_put_back(world):
    before = digest(world.root)
    world.mode = "hang"
    world.unit = dc.replace(world.unit, limit=2)
    assert world.run() == rj.FAILED
    assert "ran out of time" in world.status()["reason"] and digest(world.root) == before
    pid = int((world.root / "pid.txt").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_a_failed_source_backs_off_and_is_tried_again_after_its_retry_days(world):
    world.mode = "short"
    assert world.run() == rj.FAILED and world.calls() == 1
    assert world.run(today=TODAY + dt.timedelta(days=1)) == 0 and world.calls() == 1
    assert world.run(today=TODAY + dt.timedelta(days=2)) == 0 and world.calls() == 1
    world.mode = "ok"
    assert world.run(today=TODAY + dt.timedelta(days=3)) == rj.CHANGED and world.calls() == 2


def test_force_builds_a_source_that_is_not_due_or_is_backing_off(world):
    world.mode = "short"
    world.run()
    world.mode = "ok"
    assert world.run(force=True) == rj.CHANGED


def test_uncommitted_work_under_data_is_never_overwritten(world):
    (world.root / "data/reference/x.csv").write_text("a,b\nmine,mine\n")
    assert world.run() == rj.FAILED and world.calls() == 0
    assert (world.root / "data/reference/x.csv").read_text() == "a,b\nmine,mine\n"


def test_publishing_that_fails_after_a_build_counts_as_a_failed_build(world):
    assert world.run() == rj.CHANGED
    rj.settle(world.state, TODAY, "the new data failed the tests and were not published", units=(world.unit,))
    assert world.status()["status"] == "failed"
    subprocess.run(["git", "-C", str(world.root), "checkout", "-q", "--", "data"], check=True, env=clean_env())  # what the job does
    assert world.run(today=TODAY + dt.timedelta(days=1)) == 0 and world.calls() == 1, "it backs off"


# --- what the health check says -----------------------------------------------------------------

def test_the_health_check_names_a_failed_a_waiting_and_an_unreachable_source():
    state = {"a": {"status": "failed", "last_attempt": "2026-12-14", "reason": "Zenodo refused (403)"},
             "b": {"status": "blocked", "last_attempt": "2026-12-14", "reason": "x.csv has 8 rows, fewer than 10"},
             "c": {"probe_failed_since": "2026-06-01", "probe_error": "OSError: 403"}, "d": {"status": "ok"}}
    units = tuple(rj.Unit(k, f"Source {k}", (), ("s", "f"), "s", 1, 1, 1, (), None) for k in "abcd")
    found = rj.problems(state, dt.date(2026, 12, 16), units)
    assert [f.split(" ")[1].strip(":") for f in found] == ["a", "b", "c"]
    assert "Zenodo refused (403)" in found[0] and "since 2026-06-01" in found[2]


def test_a_probe_that_fails_for_a_week_is_not_yet_a_problem():
    state = {"a": {"probe_failed_since": "2026-12-09", "probe_error": "OSError"}}
    unit = rj.Unit("a", "A", (), ("s", "f"), "s", 1, 1, 1, (), None)
    assert rj.problems(state, dt.date(2026, 12, 16), (unit,)) == []


# --- the downloads --------------------------------------------------------------------------------

@pytest.fixture
def server():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "1000" if self.path == "/short" else "5")
            self.end_headers()
            self.wfile.write(b"hello")
        def log_message(self, *args):
            pass
    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_a_download_is_written_whole_and_a_short_one_leaves_nothing(server, tmp_path):
    net = rj.Net()
    assert net.download(f"{server}/whole", tmp_path / "whole.bin").read_bytes() == b"hello"
    with pytest.raises(rj.Failed, match="incomplete|could not download"):
        net.download(f"{server}/short", tmp_path / "short.bin")
    assert not (tmp_path / "short.bin").exists() and not list(tmp_path.glob("*.part"))


def test_a_download_still_young_is_not_fetched_again(server, tmp_path):
    (tmp_path / "kept.bin").write_bytes(b"held")
    assert rj.Net().download(f"{server}/whole", tmp_path / "kept.bin").read_bytes() == b"held"


def test_a_full_disk_stops_a_download_before_it_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(rj.shutil, "disk_usage", lambda p: type("U", (), {"free": 1e9})())
    with pytest.raises(rj.Failed, match="GB free"):
        rj.Net().download("http://127.0.0.1:9/never", tmp_path / "big.bin")


# --- what the publishers answer ----------------------------------------------------------------------

def test_the_geofabrik_and_overture_answers_are_read():
    net = FakeNet({rj.GEOFABRIK_STATE: b"# n\ntimestamp=2026-12-15T21\\:21\\:14Z\nsequenceNumber=5002\n",
                   rj.OVERTURE_CATALOG: {"latest": "2026-12-16.0"}})
    found = rj.probe_distances(net, REPO)
    assert found.data == {"release": "2026-12-16.0", "osm": "2026-12-15T21:21:14Z"} and not found.newer


def test_an_answer_that_has_changed_shape_is_a_failed_question_not_a_wrong_release():
    net = FakeNet({rj.GEOFABRIK_STATE: b"<html>moved</html>", rj.OVERTURE_CATALOG: {"latest": "2026-12-16.0"}})
    with pytest.raises(ValueError):
        rj.probe_distances(net, REPO)
    net = FakeNet({rj.GEOFABRIK_STATE: b"timestamp=2026-12-15T21:21:14Z", rj.OVERTURE_CATALOG: {"latest": "soon"}})
    with pytest.raises(ValueError):
        rj.probe_distances(net, REPO)


def test_a_newer_climate_atlas_is_a_reason_and_an_older_or_equal_one_is_not():
    record = lambda v: {"files": [{"key": f"DMI_Klimaatlas_{v}_All-indicators.xlsx",
                                   "links": {"self": f"https://zenodo.org/files/{v}"}}]}
    held = json.loads((REPO / "data/reference/outlook_source.json").read_text())["version"]
    assert not rj.probe_outlook(FakeNet({rj.ZENODO_LATEST: record(held)}), REPO).newer
    newer = rj.probe_outlook(FakeNet({rj.ZENODO_LATEST: record("v2099a")}), REPO)
    assert newer.newer and newer.data["file"].startswith("DMI_Klimaatlas_v2099a")
    with pytest.raises(ValueError):
        rj.probe_outlook(FakeNet({rj.ZENODO_LATEST: {"files": [{"key": "notes.pdf", "links": {"self": "x"}}]}}), REPO)


def test_without_zenodo_the_outlook_is_not_built_blind(tmp_path):
    ctx = rj.Ctx(REPO, tmp_path, FakeNet(), TODAY, None, [])
    with pytest.raises(rj.Failed, match="by hand"):
        rj.steps_outlook(ctx, None)


# --- the real configuration -----------------------------------------------------------------------

def test_every_hand_built_source_the_health_check_watches_has_a_rebuild():
    covered = {name for unit in rj.UNITS for name in unit.manual}
    assert set(checks.MANUAL) <= covered | set(rj.BY_HAND)
    assert not covered & set(rj.BY_HAND)  # a source is rebuilt by a unit or by a person, not both


def test_every_unit_present_in_this_checkout_has_its_stamp_files_and_a_cadence_the_health_check_tolerates():
    for unit in rj.UNITS:
        if not (REPO / unit.script).exists():
            continue
        file, field = unit.stamp
        record = json.loads((REPO / "data/reference" / file).read_text(encoding="utf-8"))
        assert dt.date.fromisoformat(record[field][:10]), unit.key
        for name in unit.outputs:
            assert (REPO / name).exists(), f"{unit.key} writes {name}, which is not published"
        for name in unit.manual:
            if name in checks.MANUAL:
                rhythm = checks.MANUAL[name][2]
                # the rebuild is tried, and retried after a failure, well before the health check calls it late
                assert unit.cadence + 4 * unit.retry < checks.PATIENCE[rhythm], name


def test_a_unit_that_this_checkout_lacks_is_one_the_readme_still_names():
    readme = (REPO / "readme.md").read_text(encoding="utf-8")
    for unit in rj.UNITS:
        assert unit.script.split("/")[-1] in readme, unit.script


def test_the_distances_unit_pins_the_overture_release_it_is_told_to():
    source = (REPO / "scripts/fetch_overture.py").read_text(encoding="utf-8")
    assert "--release" in source and "release/{release}/" in source and "release/{RELEASE}/" not in source


def test_the_climate_version_is_read_from_the_file_the_build_writes():
    import climate
    record = json.loads((REPO / "data/reference/outlook_source.json").read_text(encoding="utf-8"))
    assert climate.VERSION == climate.version() == record["version"]
    assert climate.RETRIEVED == climate.retrieved() and climate.RETRIEVED.endswith(dt.date.fromisoformat(record["retrieved"]).strftime("%B %Y"))
    with pytest.raises(AttributeError):
        climate.NOT_THERE


# --- the job ---------------------------------------------------------------------------------------

JOB = (REPO / "scripts/refresh_job.sh").read_text(encoding="utf-8")


def job_function(name):
    """A function of the job: the one-line form first, so that it does not run on into the next."""
    return (re.search(rf"^{name}\(\) \{{[^\n]*\}}$", JOB, re.M) or re.search(rf"^{name}\(\) \{{.*?^\}}", JOB, re.S | re.M))[0]


def test_the_job_runs_the_statistical_stage_first_and_both_always():
    tail = JOB[JOB.index("\nrun_job() {"):]
    assert tail.index("statistics_stage") < tail.index("reference_stage")
    assert "statistics_stage || status=1" in tail and "reference_stage || status=1" in tail
    assert 'exit "$status"' in tail


def test_the_whole_run_is_one_function_read_before_the_checkout_replaces_the_script():
    """A shell that reads on from a script that git has just rewritten runs the wrong lines."""
    body = JOB[JOB.index("\nrun_job() {"):]
    assert body.index("git checkout -q --force --detach origin/main") > 0
    assert JOB.rstrip().endswith("\nrun_job"), "the last line is the call, read before anything is replaced"
    top_level = [l for l in JOB[:JOB.index("\nrun_job() {")].splitlines()
                 if l and not l[0].isspace() and not l.startswith(("#", "}")) and "() {" not in l]
    assert not [l for l in top_level if "git checkout" in l or "reference_stage" in l or "statistics_stage" in l]


def test_a_push_that_another_session_got_in_front_of_is_rebased_and_tried_once_more():
    push = JOB[JOB.index("git push"):JOB.index("git ls-remote")]
    assert "git rebase -q origin/main" in push and "git rebase --abort" in push and push.count("git push") == 2


def test_the_shell_limit_is_a_backstop_above_the_sum_of_the_units_own_limits():
    shell = int(re.search(r"limit (\d+) uv run python reference_jobs.py --run", JOB)[1])
    assert shell > max(u.limit for u in rj.UNITS) + 1200 + 600  # one build, then the gold rebuild, then slack


def test_the_backstop_names_every_builder_a_unit_may_start():
    pattern = re.search(r"pkill -f '([^']+)'", JOB)[1]
    for unit in rj.UNITS:
        for step in unit.steps(rj.Ctx(REPO, Path("/nonexistent"), type("N", (), {"download": lambda s, u, d, **k: d})(),
                                      TODAY, None, []),
                               rj.Probe("2026-12-16.0", False, "", {"release": "2026-12-16.0", "url": "u", "file": "f.xlsx"})
                               if unit.key != "outlook" else rj.Probe("v1", True, "", {"url": "u", "file": "f.xlsx"})):
            script = next((a for a in step if a.startswith("scripts/")), None)
            assert re.search(pattern.replace(r"\.py", ".py"), f"python {script}"), (unit.key, script)


@pytest.mark.parametrize("codes, tests_pass, expect", [
    ([0], True, []),
    ([10, 0], True, ["push", "notify:Rebuilt"]),
    ([10, 0], False, ["put_back", "settle"]),
    ([1, 0], True, ["notify_once:A rebuild did not publish"]),
    ([137], True, ["put_back", "pkill"]),
])
def test_the_reference_stage_publishes_a_rebuild_puts_back_a_failed_one_and_stops_a_hung_one(tmp_path, codes, tests_pass, expect):
    log = tmp_path / "calls.txt"
    (tmp_path / "codes").write_text("\n".join(map(str, codes)))
    functions = "\n".join(job_function(n) for n in
                          ("reference_stage", "publish_changes", "put_back", "problem", "last_line", "log"))
    shell = f"""
LOG='{tmp_path}/log.txt'; SECONDS=0; PUBLISHED=; PUSHED_SHA=
echo '[2026-12-16 08:00:00] rebuilt: DMI Climate Atlas; ready to test and publish' > "$LOG"
notify() {{ echo "notify:$1" >> '{log}'; }}
notify_once() {{ echo "notify_once:$1" >> '{log}'; }}
limit() {{ shift; "$@"; }}
uv() {{
  case "$*" in
    *reference_jobs.py*--run*) code=$(head -n1 '{tmp_path}/codes'); sed -i '' 1d '{tmp_path}/codes'; return "${{code:-0}}" ;;
    *reference_jobs.py*--settle*) echo "settle" >> '{log}' ;;
    *pytest*) echo "pytest:0" >> '{log}'; return {0 if tests_pass else 1} ;;
  esac
}}
git() {{
  case "$1" in
    checkout) echo put_back >> '{log}' ;;
    push) echo push >> '{log}' ;;
    rev-parse) echo abcdef1234567 ;;
    ls-remote) printf 'abcdef1234567\\trefs/heads/main\\n' ;;
    diff) return 1 ;;
  esac
  return 0
}}
pkill() {{ echo pkill >> '{log}'; }}
{functions}
reference_stage
"""
    ran = subprocess.run(["bash", "-c", shell], capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    for item in expect:
        assert any(c.startswith(item) for c in calls), (item, calls, ran.stderr)
    if not expect:
        assert calls == [], "nothing due: nothing is tested, committed or announced"
    if expect == ["put_back", "settle"]:
        assert "push" not in calls


def test_the_health_check_reads_the_rebuild_state_and_says_the_cause(tmp_path):
    sys.path.insert(0, str(REPO / "scripts"))
    import health_check
    log = tmp_path / "log.txt"
    log.write_text("[2026-12-16 08:20:30] ok: nothing to publish\n")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"distances": {"status": "failed", "last_attempt": "2026-12-15",
                                               "reason": "only 1.2 GB free on the disk"}}))
    found = health_check.problems(REPO, log, dt.datetime(2026, 12, 16, 10, 5), state)
    assert any("OpenStreetMap extract and Overture places was not rebuilt (2026-12-15): only 1.2 GB free" in c for c in found)
    assert not any("was not rebuilt" in c for c in health_check.problems(REPO, log, dt.datetime(2026, 12, 16, 10, 5)))


# --- audit of 16 December 2026: the gold copies of the rebuilt tables are held on every column ---------

def _table(spec):
    import pandas as pd
    return pd.read_csv(REPO / "data/gold" / spec.name, dtype={"area_code": str, "postcode": str})


def _planted(spec, how):
    import pandas as pd
    t = _table(spec).copy()
    if how == "duplicates":
        return pd.concat([t, t.sample(frac=0.2, random_state=1)])
    if how == "blank release":
        t[spec.version] = None
    elif how == "group blank":
        t.loc[t[spec.group[0]] == t[spec.group[0]].iloc[0], spec.value] = None
    elif how == "lost column":
        t = t.drop(columns=[spec.extra[0]])
    elif how == "change blank":
        t["change"] = None
    else:  # one more figure zeroed
        t[how] = 0
    return t


@pytest.mark.parametrize("spec, how", [
    (rj_spec, how) for rj_spec, hows in (
        (__import__("reference").DISTANCES, ["duplicates", "blank release", "group blank", "lost column",
                                             "mean_m", "p10_m", "p90_m", "within_1km"]),
        (__import__("reference").OUTLOOK, ["duplicates", "blank release", "group blank", "lost column",
                                           "change blank", "value_low", "value_high"]),
    ) for how in hows])
def test_a_rebuilt_reference_table_with_one_column_wrong_is_refused(spec, how):
    import reference
    with pytest.raises(checks.Refused):
        reference.hold(spec, _table(spec), _planted(spec, how))


def test_the_published_tables_pass_their_own_holds():
    import reference
    for spec in (reference.DISTANCES, reference.OUTLOOK):
        assert reference.hold(spec, _table(spec), _table(spec))


def test_a_git_hook_environment_never_reaches_the_repositories_these_tests_make(tmp_path, monkeypatch):
    """The first pre-push run set GIT_DIR, and `git init` then marked the real repository bare (16 Dec 2026)."""
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    subprocess.run(["git", "init", "-q", str(decoy)], check=True, env=clean_env())
    config = (decoy / ".git/config").read_text()
    monkeypatch.setenv("GIT_DIR", str(decoy / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(decoy / ".git/index"))
    World(tmp_path / "world")
    assert (decoy / ".git/config").read_text() == config and "bare = false" in config
    assert (tmp_path / "world/.git").is_dir()
    world = World(tmp_path / "world2")
    assert world.run() == rj.CHANGED, "the clean-tree check asks about its own repository"
