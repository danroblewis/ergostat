"""Replaying a recording (``ergostat run --replay FILE``, docs/DEVELOPMENT.md, *Replaying a recording*): the engine runs
on a virtual clock (``vclock.py``) that starts at the recording's first event, and the recording's events are recorded
at their own times, in place of the daemons and collectors, which do not run.

A recording is JSON lines, one event each, in time order::

    {"at": EPOCH, "event": TYPE, "source": NAME, "item": ID, "data": {...}}

(``source`` and ``item`` optional; ``type`` may stand for ``event`` and ``time`` for ``at``, so a record's own events
are a recording.) ``ergostat event --recording`` writes one from any home's record: the world's events, not ergostat's
own nor those of the blocks it runs, which the replay makes again."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import vclock

SOURCE = "replay"                       # an event's source when its line names none


def lines(path: Path):
    """The recording's events, each ``(at, type, item, source, data)``, in its order; a bad line is an error."""
    with open(path, encoding="utf-8") as f:
        for n, text in enumerate(f, 1):
            text = text.strip()
            if not text:
                continue
            try:
                o = json.loads(text)
                at = float(o["at"] if "at" in o else o["time"])
                t = o.get("event") or o.get("type")
                if not isinstance(t, str) or not t:
                    raise ValueError("no event type")
                data = o.get("data") or {}
                if not isinstance(data, dict):
                    raise ValueError("data is not an object")
            except (ValueError, KeyError, TypeError) as e:
                raise ValueError(f"{path}:{n}: {type(e).__name__}: {e}") from None
            yield at, t, o.get("item"), o.get("source") or SOURCE, data


def span(path: Path) -> tuple[float, float, int]:
    """(first at, last at, events) of a recording."""
    first = last = None
    n = 0
    for at, *_ in lines(path):
        first = at if first is None else first
        last, n = at, n + 1
    if first is None:
        raise ValueError(f"{path}: no events")
    return first, last, n


def prepare(args) -> None:
    """``ergostat run --replay FILE``, first call: the clock described in the environment, and this command run again
    in a fresh interpreter (its hash seed pinned) that installs it before anything reads the time. Does not return."""
    path = Path(args.replay).resolve()
    first, last, n = span(path)
    speed = "fast" if args.speed is None else repr(float(args.speed))
    folder = Path(tempfile.mkdtemp(prefix="ergostat-vclock-"))
    env = {vclock.ENV: str(folder / "clock"), vclock.ENV_ROLE: "lead", vclock.ENV_START: repr(first - 1.0),
           vclock.ENV_SPEED: speed, vclock.ENV_SEED: str(args.seed), vclock.ENV_R0: repr(vclock.real_monotonic()),
           "PYTHONHASHSEED": str(args.seed), vclock.ENV_SERIAL: "1" if getattr(args, "serial", False) else "0"}
    os.environ.update(env)
    argv = [sys.executable, "-m", "ergostat", *sys.argv[1:]]
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, argv)


class Player:
    """The recording's events recorded at their own times (a thread on the virtual clock); ``done`` once the last is,
    and ``after`` simulated seconds more have passed (or at ``until``, if sooner)."""

    def __init__(self, p, path: Path, say, after: float = 0.0, until: float | None = None):
        self.p, self.path, self.say, self.after, self.until = p, Path(path), say, after, until
        self.done = threading.Event()
        self.n = 0
        self.began_real = vclock.real_monotonic()
        self.began = time.time()
        self.last = None

    def start(self) -> None:
        threading.Thread(target=self.run, name="ergostat-replay", daemon=True).start()

    def run(self) -> None:
        try:
            for at, t, item, source, data in lines(self.path):
                if self.until is not None and at > self.until:
                    break
                vclock.sleep_until(at)
                self.p.events.add(t, item=item, source=source, data=data, at=at)
                self.n, self.last = self.n + 1, at
            end = (self.last or time.time()) + self.after
            if self.until is not None:
                end = min(end, self.until)
            vclock.sleep_until(end)
        except Exception as e:                          # noqa: BLE001  (said; the run ends)
            self.say(f"replay: {type(e).__name__}: {e}")
        finally:
            took = vclock.real_monotonic() - self.began_real
            sim = time.time() - self.began
            self.say(f"replay: {self.n} events recorded, {sim / 60:.1f} simulated minutes in {took:.1f}s "
                     f"({sim / took if took > 0 else 0:.0f}x)" + _stalls())
            self.done.set()


def _stalls() -> str:
    c = vclock.CLOCK
    n = getattr(c, "stalls", 0)
    return f"; the clock stalled {n} times (not exact)" if n else ""


def recording(p, sources: list[str] | None = None, since: float | None = None, until: float | None = None):
    """The world's events of ``p``'s record, as a recording's lines: those from ``sources`` if named, else every event
    whose source is neither ergostat nor a block the engine runs itself (a daemon's collector is the world's), and none
    of ergostat's own types."""
    from .runner import OWN_TYPES
    spec = getattr(p.model, "spec", None)
    ran = {n for n, b in (spec.blocks.items() if spec is not None else []) if not b.params.get("daemon")}
    own = (*OWN_TYPES, "block.", "sensor.")
    for e in p.events.query(n=None, since=since, until=until):
        src = e.get("source")
        if sources:
            if src not in sources:
                continue
        elif src in (None, "ergostat") or src in ran or e["type"].startswith(own):
            continue
        line = {"at": e["time"], "event": e["type"], "source": src}
        if e.get("item") is not None:
            line["item"] = e["item"]
        line["data"] = e.get("data") or {}
        yield line
