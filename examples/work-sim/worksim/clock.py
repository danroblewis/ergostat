"""The one clock: a virtual time every module reads, as seconds after ``t0`` (an epoch), never the wall clock.

The package world steps in working days (``day(d, hour)``), the PR world in seconds (``advance(s)``), the calendar world
on its compressed calendar (``at(offset)``); each stamps what it records with ``clock.now_at()``. The clock never goes
back: a module that asks for an earlier time gets an error, since the recording must be in time order.
"""
from __future__ import annotations

import datetime as dt

DAY = 86400.0
HOUR = 3600.0


class Clock:
    def __init__(self, t0: float, now: float = 0.0):
        self.t0 = float(t0)
        self.now = float(now)

    @classmethod
    def at_date(cls, iso: str) -> "Clock":
        """A clock whose zero is ``iso`` (UTC), e.g. ``2026-12-07`` or ``2026-11-04T14:14:16``."""
        d = dt.datetime.fromisoformat(iso)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return cls(d.timestamp())

    def now_at(self) -> float:
        """The epoch of now."""
        return self.t0 + self.now

    def at(self, offset: float) -> float:
        return self.t0 + float(offset)

    def advance(self, to: float) -> float:
        """Move to ``to`` seconds after t0 (never back)."""
        to = float(to)
        if to < self.now:
            raise ValueError(f"the clock does not go back: {to} < {self.now}")
        self.now = to
        return self.now

    def day(self, d: int, hour: float = 9.0) -> float:
        """Move to working day ``d`` at ``hour`` (day 0 is t0's date)."""
        return self.advance(d * DAY + hour * HOUR)

    def date(self, d: int | None = None) -> str:
        """The ISO date of day ``d`` (default: today on the clock)."""
        off = self.now if d is None else d * DAY
        return dt.datetime.fromtimestamp(self.t0 + off, dt.timezone.utc).date().isoformat()
