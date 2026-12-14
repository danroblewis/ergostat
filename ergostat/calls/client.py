"""The client end of the engine's socket (``server.py``): one JSON line asked, one JSON line answered. The standard
library only, so a step's own Python can use it as it is:

    from ergostat.calls.client import call
    call("event", events=[{"event": "ticket.noted", "item": "ticket/12", "data": {...}}])

``Unavailable`` when no engine listens (the caller does what it did before), a run's after ``bound()`` s of retries."""

from __future__ import annotations

import json
import os
import re
import socket
import time
import uuid
from pathlib import Path

from . import POINTER, SOCKET


class Unavailable(OSError):
    """No engine answers here."""


class Elsewhere(Unavailable):
    """The engine there runs another project (never asked again)."""


RETRY = 120.0                    # seconds a run's call tries again while no engine answers (ERGOSTAT_CALL_RETRY)
MOST_RETRY = 3600.0
GONE = 10.0                      # seconds a call waits for a socket removed (a final stop; a restart leaves it) to come back


class Refused(Exception):
    """The engine answered: refused (what the command line says, and the exit it gives)."""

    def __init__(self, why: str, code: int = 2):
        super().__init__(why)
        self.code = code


def find(start: Path | None = None) -> str | None:
    """The socket of the engine running this project: ``ERGOSTAT_SOCKET`` (a run's), else the project's state
    directory (found without loading the model: its main file's ``name:``)."""
    got = os.environ.get("ERGOSTAT_SOCKET")
    if got:
        return got
    d = state_of(start or Path.cwd())
    if d is None:
        return None
    ptr = d / POINTER
    if ptr.is_file():
        return ptr.read_text().strip() or None
    return str(d / SOCKET) if (d / SOCKET).exists() else None


NAME = re.compile(r"""^name:\s*(?:"([^"]*)"|'([^']*)'|([^\s#'"][^#]*?))\s*(?:#.*)?$""", re.M)


def root_of(start: Path) -> Path | None:
    """The folder of the project's main file at or above ``start`` (as ``model.find`` finds it)."""
    here = start.resolve()
    for d in (here, *here.parents):
        if (d / "ergostat.yaml").is_file() or (d / "ergostat.toml").is_file():
            return d
    return None


def state_of(start: Path) -> Path | None:
    """The state directory of the project at or above ``start``, as ``store.Project`` names it, read cheaply; None when
    it cannot be told without the model (no ergostat.yaml, or a name it cannot read)."""
    import hashlib
    from ..homedir import home as where
    home = where()                                                                  # (as store.home)
    here = start.resolve()
    for d in (here, *here.parents):
        main = d / "ergostat.yaml"
        if main.is_file():
            try:
                m = NAME.search(main.read_text(encoding="utf-8"))
            except OSError:
                return None
            name = next((g for g in m.groups() if g is not None), None) if m else d.name
            if not name:
                return None
            key = f"{name}-{hashlib.sha256(str(d.resolve()).encode()).hexdigest()[:8]}"
            sd = home / key
            return sd if sd.is_dir() else None
        if (d / "ergostat.toml").is_file():
            return None
    return None


def bound() -> float:
    """A run's call tries again for ``ERGOSTAT_CALL_RETRY`` s (default 2 min, at most 1 h); 0 with no ERGOSTAT_SOCKET."""
    try:
        got = float(os.environ.get("ERGOSTAT_CALL_RETRY") or RETRY) if os.environ.get("ERGOSTAT_SOCKET") else 0.0
    except ValueError:
        return RETRY
    return min(max(got, 0.0), MOST_RETRY) if got == got else RETRY


def call(op: str, path: str | None = None, timeout: float = 60.0, retry: float | None = None, **args) -> dict:
    """Ask the engine, retried for ``retry`` s (``bound()``) with one key; Unavailable, or Refused when it says no."""
    path = path or find()
    if not path:
        raise Unavailable("no engine socket")
    args.setdefault("call", uuid.uuid4().hex)
    end = time.monotonic() + (bound() if retry is None else min(max(retry, 0.0), MOST_RETRY))
    pause, gone = 0.05, None
    while True:
        try:
            return once(op, path, timeout, args)
        except Unavailable as e:
            now = time.monotonic()
            gone = None if os.path.exists(path) else gone or now      # (a killed or restarting engine leaves it)
            if isinstance(e, Elsewhere) or now >= end or gone is not None and now - gone >= GONE or not owner(path).is_dir():
                raise
            time.sleep(min(pause, end - now))
            pause = min(pause * 2, 2.0)


def owner(path: str) -> Path:
    """The folder whose engine answers at ``path`` (the run's state dir, else the socket's); gone: none comes back.
    The run's state dir when the socket is the whole engine's, or a shard's (SPEC §9.8): in it, or its short one."""
    from .server import path_for, short
    here = os.environ.get("ERGOSTAT_STATE_DIR")
    if here and (str(path_for(Path(here))) == path or Path(path).parent in (Path(here), short())):
        return Path(here)
    return Path(path).parent


def once(op: str, path: str, timeout: float, args: dict) -> dict:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    buf = b""
    try:
        try:
            s.connect(path)
        except OSError as e:
            raise Unavailable(str(e)) from None
        try:
            s.sendall(json.dumps({"op": op, **args}, default=str).encode() + b"\n")
            while not buf.endswith(b"\n"):
                got = s.recv(65536)
                if not got:
                    break
                buf += got
        except ConnectionError:                          # it stopped before it answered: asked again
            buf = b""
    finally:
        s.close()
    if not buf.endswith(b"\n"):
        raise Unavailable("the engine closed the connection")
    out = json.loads(buf)
    if "elsewhere" in out:
        raise Elsewhere(f"the engine there runs {out['elsewhere']}")
    if "error" in out:
        raise Refused(out["error"], int(out.get("code") or 2))
    return out


# ---- reading items: THE way a program reads them (SPEC §9.5, *Reading items*)

def _reading(after, wait) -> dict:
    """A read's ``after`` (in a run, by default, the record as it was when the run started: ``ERGOSTAT_SEQ``) and
    ``wait``."""
    after = after if after is not None else os.environ.get("ERGOSTAT_SEQ") or None
    return {**({"after": str(after)} if after not in (None, "") else {}), **({"wait": wait} if wait is not None else {})}


def item(id: str, materialization: str | None = None, after=None, wait: float | None = None, path: str | None = None) -> dict | None:
    """One item, as ``ergostat item ID --json`` answers it; None when there is no such item. ``after`` (an event id
    or a seq): answered once the record holds it (``wait`` s at most, default 10; Refused, code 3, past it)."""
    try:
        got = call("item", path=path, id=id, **({"materialization": materialization} if materialization else {}), **_reading(after, wait))
    except Refused as e:
        if e.code == 2 and str(e).startswith("no item"):
            return None
        raise
    return got["item"]


def items(materialization: str | None = None, state: str | None = None, offset: int = 0, after=None,
          wait: float | None = None, path: str | None = None) -> dict:
    """A page of items (500 at most, from ``offset``), as ``ergostat item --materialization K --state S --json`` answers:
    ``items``, ``total`` (how many match) and ``materializations``. ``after`` and ``wait`` as for ``item``."""
    return call("items", path=path, **({"materialization": materialization} if materialization else {}),
                **({"state": state} if state else {}), offset=offset, **_reading(after, wait))


def every(materialization: str | None = None, state: str | None = None, after=None, wait: float | None = None,
          path: str | None = None) -> list[dict]:
    """Every matching item, a page at a time (the first page waits for ``after``; the rest read on from it)."""
    first = items(materialization, state, 0, after, wait, path)
    out = list(first["items"])
    while len(out) < first["total"]:
        more = items(materialization, state, len(out), path=path)["items"]
        if not more:
            break
        out += more
    return out


def main(argv: list[str] | None = None) -> int:
    """``python -m ergostat.calls.client item ID | items`` (``$ERGOSTAT_READ`` in a run): the item(s) as JSON, from
    the running engine in milliseconds; with no engine listening, from ``ergostat item ... --json`` (the same answer,
    slower)."""
    import argparse
    import sys
    ap = argparse.ArgumentParser(prog="ergostat-read", description="Read items from the running engine (JSON).")
    sub = ap.add_subparsers(dest="what", required=True)
    one = sub.add_parser("item", help="one item, as `ergostat item ID --json`")
    one.add_argument("id")
    many = sub.add_parser("items", help="the items, as `ergostat item --materialization K --state S --json`")
    many.add_argument("--state")
    many.add_argument("--offset", type=int, default=0)
    many.add_argument("--all", action="store_true", help="every one, paged: a JSON list of the items")
    for x in (one, many):
        x.add_argument("--materialization")
        x.add_argument("--after", metavar="EVENT", help="once the record holds this event (an id, or a seq)")
        x.add_argument("--wait", type=float, metavar="S", help="for --after, at most this long (default 10, at most 30)")
    a = ap.parse_args(argv)
    try:
        if os.environ.get("ERGOSTAT_NO_SOCKET"):
            raise Unavailable("ERGOSTAT_NO_SOCKET")
        if a.what == "item":
            got = item(a.id, a.materialization, a.after, a.wait)
            if got is None:
                print(f"no item {a.id!r}", file=sys.stderr)
                return 2
        elif a.all:
            got = every(a.materialization, a.state, a.after, a.wait)
        else:
            got = items(a.materialization, a.state, a.offset, a.after, a.wait)
    except Refused as e:
        print(str(e), file=sys.stderr)
        return e.code
    except Unavailable:
        if a.what == "items" and (a.all or a.offset):
            print("no engine answers here: --all and --offset need it (ergostat item --materialization K --json lists 500)",
                  file=sys.stderr)
            return 1
        from ..cli import main as full
        return full(["item", *([a.id] if a.what == "item" else []), "--json",
                     *(["--materialization", a.materialization] if a.materialization else []),
                     *(["--state", a.state] if a.what == "items" and a.state else []),
                     *(["--after", a.after] if a.after else []), *(["--wait", f"{a.wait:g}"] if a.wait is not None else [])])
    print(json.dumps(got, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
