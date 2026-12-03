"""Read-your-writes for the item reads (SPEC §9.5, *Reading items*): ``ergostat item --after X``, the socket's
``item`` / ``items`` calls with ``after``, and ``GET /api/items...?after=X`` wait, bounded, until the record holds event
``X`` (an event id, or a ``seq``), then answer from the record as it is then (the item index catches up on every read,
``itemindex.index_for``), so a listing never misses an event its caller saw recorded.

A run is given ``ERGOSTAT_SEQ``, the record's last ``seq`` when it started: its reads wait for that by default, so a
run reads every event recorded before it began. That costs one lookup when, as usual, it is already there.

Never a scan: an id is one lookup by its unique index, a seq one ``max(seq)``."""

from __future__ import annotations

import os
import time

WAIT = 10.0                      # seconds a read waits for its event, at most (``wait``'s default)
MOST = 30.0                      # the longest wait a caller may ask for


class NotYet(Exception):
    """The event was not recorded within the wait."""


def default() -> str | None:
    """What a read waits for when it names nothing: in a run, the record as it was when the run started."""
    return os.environ.get("ERGOSTAT_SEQ") or None


def seq_of(events, after) -> int | None:
    """The ``seq`` that ``after`` names: a number is one; an id is its event's (None while it is not recorded)."""
    s = str(after).strip()
    if s.isdigit():
        return int(s)
    got = events.get_many([s]).get(s)
    return int(got["seq"]) if got and got.get("seq") is not None else None


def wait(events, after, timeout: float | None = None) -> int | None:
    """Until the record holds ``after`` (an event id or a seq; None or empty: nothing to wait for), at most ``timeout``
    seconds (``WAIT``, capped at ``MOST``): its seq, or ``NotYet``."""
    if after is None or str(after).strip() == "":
        return None
    timeout = WAIT if timeout is None else min(max(float(timeout), 0.0), MOST)
    from ..notify import of
    end = time.monotonic() + timeout
    board = of(events)
    mark = board.n if board is not None else 0
    while True:
        seq = seq_of(events, after)
        if seq is not None and events.last_seq() >= seq:
            return seq
        left = end - time.monotonic()
        if left <= 0:
            raise NotYet(f"event {after} is not recorded yet (waited {timeout:g}s)")
        if board is not None:                    # woken by a write; looked at again now and then all the same
            mark = board.wait(mark, min(left, 0.1))
        else:
            time.sleep(min(left, 0.05))
