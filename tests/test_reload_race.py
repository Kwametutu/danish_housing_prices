"""Simultaneous first visitors never drop modules another session is importing."""

import ast
import sys
import threading
import types
from pathlib import Path

from streamlit.testing.v1 import AppTest

import reloads

ROOT = Path(__file__).resolve().parent.parent
OURS = next(ast.literal_eval(n.value) for n in ast.parse((ROOT / "app.py").read_text()).body
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_OURS")


class Pause:
    """A meta-path finder that holds the first importer of our modules half way, and the next one after it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.first = None
        self.second = None
        self.asked = 0
        self.first_held = threading.Event()   # the first session stands inside an import
        self.second_asked = threading.Event()  # another session reached the import system
        self.go = threading.Event()           # let the first session on
        self.done = threading.Event()         # let everyone on

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in OURS:
            return None
        me = threading.get_ident()
        with self.lock:
            if self.first is None:
                self.first = me
            elif me != self.first and self.second is None:
                self.second = me
        if me == self.first:
            self.asked += 1
        # The first request is for area_profile itself; hold the first visitor at the next one, when
        # area_profile is in sys.modules but not yet finished (and so not yet stamped).
        if me == self.first and self.asked == 2:
            self.first_held.set()
            self.go.wait(60)
        elif me == self.second and not self.second_asked.is_set():
            self.second_asked.set()
            self.done.wait(60)
        return None


def test_a_second_first_visitor_cannot_drop_what_the_first_is_importing():
    for name in OURS:
        sys.modules.pop(name, None)
    pause = Pause()
    sys.meta_path.insert(0, pause)
    apps = {}

    def visit(label):
        apps[label] = AppTest.from_file("../app.py", default_timeout=90).run()

    one = threading.Thread(target=visit, args=("one",))
    two = threading.Thread(target=visit, args=("two",))
    try:
        one.start()
        assert pause.first_held.wait(60), "the first visitor never reached an import"
        two.start()
        # With the fault the second visitor drops the half-imported modules and asks for them again at once;
        # with the fix it waits for the first, so give it a moment and then let the first go on.
        pause.second_asked.wait(3)
        pause.go.set()
        one.join(120)
    finally:
        pause.go.set()
        pause.done.set()
        two.join(120)
        sys.meta_path.remove(pause)
    assert not one.is_alive() and not two.is_alive()
    assert not apps["one"].exception, [e.value for e in apps["one"].exception]
    assert not apps["two"].exception, [e.value for e in apps["two"].exception]


def _fake(tmp_path, name, stamped):
    file = tmp_path / f"{name}.py"
    file.write_text("x = 1\n")
    module = types.ModuleType(name)
    module.__file__ = str(file)
    if stamped:
        module._mtime = file.stat().st_mtime_ns
    return module, file


def test_modules_are_dropped_together_only_when_one_is_unstamped_or_changed(tmp_path, monkeypatch):
    a, a_file = _fake(tmp_path, "zz_a", stamped=True)
    b, _ = _fake(tmp_path, "zz_b", stamped=True)
    for module in (a, b):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    names = ("zz_a", "zz_b", "zz_not_loaded")
    assert not reloads.drop_if_stale(names)           # whole and unchanged: kept
    assert sys.modules["zz_a"] is a and sys.modules["zz_b"] is b
    a_file.write_text("x = 2\n")                       # a push changed one file
    import os
    os.utime(a_file, ns=(a._mtime + 10**9, a._mtime + 10**9))
    assert reloads.drop_if_stale(names)
    assert "zz_a" not in sys.modules and "zz_b" not in sys.modules
    monkeypatch.setitem(sys.modules, "zz_b", _fake(tmp_path, "zz_b", stamped=False)[0])
    assert reloads.drop_if_stale(names)               # imported outside the app, never stamped: dropped


def test_the_import_block_of_the_app_runs_under_the_shared_lock():
    tree = ast.parse((ROOT / "app.py").read_text())
    blocks = [n for n in tree.body if isinstance(n, ast.With)
              and ast.unparse(n.items[0].context_expr) == "reloads.LOCK"]
    assert len(blocks) == 1
    assert "setdefault('_mtime'" in ast.unparse(blocks[0]), "the modules are not stamped under the lock"
    outside = {a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    assert not set(OURS) & outside, "a module of ours imported outside the lock"


def test_a_file_that_changes_while_it_is_imported_is_read_again(monkeypatch):
    """A push writes its files one after another: theme.py can be replaced after this run imported it."""
    for name in OURS:
        sys.modules.pop(name, None)
    changed = []

    class Push:
        def find_spec(self, name, path=None, target=None):
            done = sys.modules.get("theme")
            if name in OURS and done and not getattr(done.__spec__, "_initializing", False):
                changed.append(True)
            return None

    real = Path.stat

    def stat(self, *args, **kwargs):
        found = real(self, *args, **kwargs)
        if changed and self.name == "theme.py":
            return types.SimpleNamespace(st_mtime_ns=found.st_mtime_ns + 10**9, st_mode=found.st_mode)
        return found

    monkeypatch.setattr(Path, "stat", stat)
    monkeypatch.setattr(sys, "meta_path", [Push(), *sys.meta_path])
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    assert not app.exception and changed, "nothing was imported after theme"
    assert reloads.stale(OURS), "the old theme.py is marked current and would be kept until a restart"
