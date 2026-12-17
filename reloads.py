"""Replace the app's modules in place after a push, one session at a time.

The host updates a running app in place: new files, the same process, the old modules still in
`sys.modules`. Every visitor's session runs `app.py` in its own thread, so the first visitors after a
push (or on a cold server) all run its import block at the same moment. Dropping modules while another
session is half way through importing them removes the module that session is about to look up
(`KeyError: 'area_profile'`). So the whole block (check, drop, import, stamp) runs under `LOCK`: a
session that arrives meanwhile waits, then finds every module whole and stamped, and drops nothing.

This module is deliberately not in the dropped list: it holds the lock the sessions share. Keep it small.
"""

import sys
import threading
from pathlib import Path

LOCK = threading.RLock()


def stamp(names) -> None:
    """Record each module's file time once it is fully imported, so a later change to the file shows."""
    for name in names:
        module = sys.modules[name]
        module._mtime = Path(module.__file__).stat().st_mtime_ns


def stale(names) -> bool:
    """Whether any loaded module is unstamped (imported outside the app) or its file has changed."""
    return any(
        (m := sys.modules.get(n)) and getattr(m, "_mtime", None) != Path(m.__file__).stat().st_mtime_ns
        for n in names
    )


def drop_if_stale(names) -> bool:
    """Drop all the modules together when any is stale (they import one another). Call under `LOCK`."""
    if not stale(names):
        return False
    for name in names:
        sys.modules.pop(name, None)
    return True
