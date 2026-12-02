"""Processes a test left going: found by a path in their command line (a test's tmp folder, or the session's), and
killed with their process groups. A compute worker's keeper (``ergostat/compute/worker --keep RUN --root ROOT``) is
started in a session of its own, so it outlives the test, its xdist worker and the run that started it, and with no
``done`` it waits a day: whatever ends a test (a pass, a failure, a timeout, its worker killed) must not leave one."""

import os
import signal
import subprocess
import time

KEEPER = "compute/worker --keep"


def _forms(path) -> list[str]:
    """``path`` as given and resolved (macOS: /var is /private/var), each ending in a separator."""
    got = []
    for p in (os.fspath(path), os.path.realpath(path)):
        p = p.rstrip(os.sep) + os.sep
        if p not in got:
            got.append(p)
    return got


def _mine() -> set[int]:
    """This process and its ancestors, never killed (nor their groups)."""
    out, pid = set(), os.getpid()
    rows = {p: pp for p, pp, _, _ in _ps()}
    while pid > 1 and pid not in out:
        out.add(pid)
        pid = rows.get(pid, 0)
    return out


def _ps():
    """(pid, ppid, pgid, command) of every process."""
    out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,ppid=,pgid=,command="], capture_output=True, text=True,
                         timeout=30).stdout
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and all(x.isdigit() for x in parts[:3]):
            yield int(parts[0]), int(parts[1]), int(parts[2]), parts[3]


def under(path) -> list[dict]:
    """Every process (but this one and its ancestors) whose command line names a path under ``path``."""
    forms, mine = _forms(path), _mine()
    return [{"pid": p, "pgid": g, "cmd": c} for p, _, g, c in _ps()
            if p not in mine and any(f in c + os.sep for f in forms)]


def keepers(procs: list[dict]) -> list[dict]:
    return [x for x in procs if KEEPER in x["cmd"]]


def kill(procs: list[dict]) -> None:
    """Each process and its group SIGKILLed: never this process's own group (a run's daemon may be in it)."""
    own = {os.getpgrp()} | {g for p, _, g, _ in _ps() if p in _mine()}
    for x in procs:
        if x["pgid"] > 1 and x["pgid"] not in own:
            try:
                os.killpg(x["pgid"], signal.SIGKILL)
            except OSError:
                pass
        try:
            os.kill(x["pid"], signal.SIGKILL)
        except OSError:
            pass


def gone(path, seconds: float = 10.0) -> list[dict]:
    """Waits up to ``seconds`` for every process under ``path`` to end; those still going."""
    end = time.monotonic() + seconds
    while (left := under(path)) and time.monotonic() < end:
        time.sleep(0.1)
    return left


def killed(path) -> list[dict]:
    """What is still going under ``path`` killed, and returned (empty: nothing was)."""
    left = under(path)
    if left:
        kill(left)
        end = time.monotonic() + 5
        while under(path) and time.monotonic() < end:
            time.sleep(0.05)
    return left


def said(procs: list[dict]) -> str:
    return "\n".join(f"  pid {x['pid']} (group {x['pgid']}): {x['cmd'][:300]}" for x in procs)
