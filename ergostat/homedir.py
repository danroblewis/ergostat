"""Where the records are: ``$ERGOSTAT_HOME``, else ``~/.ergostat`` (the owner's). Standard library only, cheap to import
(the call client reads it before anything else).

``FORBIDDEN_ERGOSTAT_HOME`` names a home this process must never use: the test suite sets it to the owner's
``~/.ergostat`` for the whole run (tests/conftest.py), so a test, or a process it starts with an environment that
dropped ``ERGOSTAT_HOME`` (most strip every ``ERGOSTAT_*`` variable, which this one is not), fails loudly here instead
of leaving a project folder in the owner's home keyed by a temporary path. Unset, as for the owner, it costs nothing."""

from __future__ import annotations

import os
from pathlib import Path

GUARD = "FORBIDDEN_ERGOSTAT_HOME"


class ForbiddenHome(RuntimeError):
    pass


def home() -> Path:
    d = Path(os.environ.get("ERGOSTAT_HOME") or Path.home() / ".ergostat")
    no = os.environ.get(GUARD)
    if no and os.path.abspath(os.path.expanduser(str(d))) == os.path.abspath(os.path.expanduser(no)):
        raise ForbiddenHome(f"ergostat home {d} is forbidden in this process ({GUARD}: a test run's, or a process it "
                            "started): set ERGOSTAT_HOME to a temporary folder (a test's `home` fixture does; a "
                            "subprocess's env must pass ERGOSTAT_HOME on, as tests/conftest.py clean_env does)")
    return d
