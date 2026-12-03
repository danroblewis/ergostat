"""The counts the sampled built-ins step on (SPEC §9.2, *Sampled*): ``each.event.TYPE`` (events of that type recorded
since the engine started) and ``each.runs.BLOCK`` (runs of it ended, counted by ``Engine.count_run``). Each is a signal
of the engine's; a change is a dirty key, so the built-ins on it are stepped at the next pass.

Events are counted from where the last look stopped: only what was written since (never the whole record), one query
per event type named, and nothing at all while no sampled built-in names one."""

from __future__ import annotations

import threading

from .gates import count_keys


class Sampling:
    def __init__(self, engine):
        self.e = engine
        self.at: dict[str, int] = {}             # event type → the seq looked to
        self.lock = threading.Lock()
        self._kept = (None, {})

    def keys(self) -> dict[str, set[str]]:
        """The counts named by the model's sampled built-ins (worked out once per model)."""
        spec = self.e.spec
        if self._kept[0] is not spec:
            self._kept = (spec, count_keys(spec))
        return self._kept[1]

    def look(self) -> None:
        types = [k.removeprefix("each.event.") for k in self.keys() if k.startswith("each.event.")]
        if not types:
            return
        with self.lock:
            ev = self.e.p.events
            top = ev.last_seq()
            moved = []
            for t in types:
                at = self.at.get(t)
                if at is None:                       # counted from now: what was recorded before ergostat started is past
                    self.at[t] = top
                    continue
                if at >= top:
                    continue
                n = sum(1 for _ in ev.query(n=None, type=t, after_seq=at, before_seq=top + 1))
                self.at[t] = top
                if n:
                    moved.append((f"each.event.{t}", n))
        if moved:
            with self.e.lock:
                for key, n in moved:
                    self.e.signals[key] = self.e.signals.get(key, 0.0) + n
                    self.e.dirty_keys.add(key)
                self.e.poked = True
            self.e.wake.set()
