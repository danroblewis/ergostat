"""A drafted program run sandboxed (SPEC §12q; docs/proposals/role-decomposition.md §4: "A drafted program runs as any
program block does (sandboxed, its timeout)").

``python -m ergostat.ladder.draft.boxed FILE [--timeout S]``: ``FILE`` copied into a fresh folder of its own and run
there by ergostat's interpreter in isolated mode under the operating system's sandbox (``ergostat.sandbox``: it may
read only that folder and the standard library, write only there and its own temporary folder, reach no network, and
is given no ``ERGOSTAT_*`` variable); its standard input passed on, its output printed, its exit its own. With no
sandbox on this machine it is not run (exit 3, said)."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

WORDS = ("sandboxed: it reads only its own folder and the Python standard library, writes only there, has no network "
         "and no ERGOSTAT_ variables, and is stopped after its timeout")


def run(file: str | Path, stdin: str, timeout: float = 30.0):
    """``FILE`` run sandboxed on ``stdin``: the sandbox's ``Result`` (``exit``, ``stdout``, ``stderr``, ``timed_out``).
    Raises ``sandbox.Unavailable`` when there is no sandbox here."""
    from ... import sandbox
    work = Path(tempfile.mkdtemp(prefix="ergostat-drafted-"))
    try:
        shutil.copy(str(file), work / "program.py")
        return sandbox.run([sys.executable, "-I", str(work / "program.py")], sandbox.Policy(work=work), stdin=stdin,
                           timeout=timeout)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def available() -> str | None:
    """Why a drafted program cannot run here (no sandbox), or None."""
    from ... import sandbox
    return None if sandbox.backend() else "no OS sandbox here (sandbox-exec on macOS, bwrap on Linux)"


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m ergostat.ladder.draft.boxed")
    ap.add_argument("file")
    ap.add_argument("--timeout", type=float, default=30.0)
    a = ap.parse_args(argv)
    from ... import sandbox
    try:
        got = run(a.file, sys.stdin.read(), a.timeout)
    except sandbox.Unavailable as e:
        print(f"not run: {e}", file=sys.stderr)
        return 3
    sys.stdout.write(got.stdout)
    sys.stderr.write(got.stderr)
    if got.timed_out:
        print(f"stopped after its timeout of {a.timeout:g}s", file=sys.stderr)
        return 124
    return got.exit if got.exit is not None else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
