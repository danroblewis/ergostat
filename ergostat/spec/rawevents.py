"""A sensor on a field of raw events (SPEC §6, *A field of raw events*): ``events: {source, type}``, events no
materialization takes, read straight off the record.

- on a stock (or an auxiliary), ``value: PATH``: the newest such event's number at PATH, a gauge's reading (the units
  a warehouse reports on hand);
- on a flow, the rate per hour over the last ``over:`` (1h): how many such events came, or with ``sum: PATH`` the sum
  of that field over them (the units shipped, an adjustment's signed delta).

A reading asks the record only for what it needs: the newest few events of the kind for a level, the window's for a
rate; never the whole record. Cost: one indexed query a reading, bounded by the window."""

from __future__ import annotations

import time

NEWEST = 20          # a level: the newest this many events of its kind looked at for one that carries the number


def number_at(data, path: str) -> float | None:
    """The number at ``path`` (dots: ``order.qty``) in an event's data, or None (absent, or not a number)."""
    x = data
    for k in str(path).split("."):
        if not isinstance(x, dict) or k not in x:
            return None
        x = x[k]
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    try:
        return float(str(x))
    except (TypeError, ValueError):
        return None


def words(q: dict) -> str:
    """The events it reads, in words: ``warehouse stock.level``."""
    return f"{q['source']} {q['type']}" if q.get("source") else str(q["type"])


def read(events, s, now: float | None = None) -> tuple[float | None, str]:
    """One reading of ``s`` (a sensor with ``events:``): the number, or None and why not (``Unmeasurable``: none of its
    events yet, said once and not a fault)."""
    from .engine import Unmeasurable
    q = s.events
    now = time.time() if now is None else float(now)
    if events is None:
        return None, "a field of raw events is read from the record, and there is none here"
    if s.of.kind == "flow":
        over = float(q.get("over") or 3600.0)
        got = events.query(n=None, type=q["type"], source=q.get("source"), since=now - over, until=now) or []
        if q.get("sum"):
            total = sum(v for e in got for v in [number_at(e.get("data"), q["sum"])] if v is not None)
        else:
            total = float(len(got))
        return total * 3600.0 / over, ""
    got = events.query(n=NEWEST, type=q["type"], source=q.get("source"), until=now) or []
    for e in reversed(got):                                 # (oldest first: the newest that carries the number)
        v = number_at(e.get("data"), q["value"])
        if v is not None:
            return v, ""
    if got:
        return None, f"the newest {words(q)} events carry no number at {q['value']}"
    return None, Unmeasurable(f"no {words(q)} event in the record yet")
