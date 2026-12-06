"""The one recording format: ergostat's replay recording (docs/DEVELOPMENT.md, *Replaying a recording*), one event a
line, ``{"at": EPOCH, "event": TYPE, "source": NAME, "item": ID, "data": {...}}``, so a run is ``ergostat run --replay
RUN/recording.jsonl`` as it stands. References and hashes only, never text:

- a type under ergostat's own prefixes (``agent.``, ``loop.``, ``block.`` ...) is refused, as a collector's would be;
- a ``text`` or ``body`` field is refused, and so is any string over 200 characters or with a line break;
- a line holding any of the run's canaries is refused (the scan after the run is the second check, not the first).

What only the grader may know goes to the world's hidden log (``truth/world.jsonl``) through ``world()``, never here.
"""
from __future__ import annotations

import json
import os
import re

OWN = ("agent.", "loop.", "valve.", "controller.", "model.", "ergostat.", "auxiliary.", "variable.", "trigger.",
       "budget.", "ladder.", "block.", "sensor.", "person.")
TYPE = re.compile(r"^[a-z][a-z0-9_-]*(\.[a-z0-9_-]+)+$")
TEXT_KEYS = {"text", "body", "comment", "response", "minutes"}
MAX_STR = 200


class RecordingError(ValueError):
    pass


def check_data(data, path="data"):
    if isinstance(data, dict):
        for k, v in data.items():
            if k in TEXT_KEYS:
                raise RecordingError(f"{path}.{k}: a text field (references and hashes only)")
            check_data(v, f"{path}.{k}")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            check_data(v, f"{path}[{i}]")
    elif isinstance(data, str):
        if len(data) > MAX_STR or "\n" in data:
            raise RecordingError(f"{path}: a string of {len(data)} characters looks like text (references only)")
    elif data is not None and not isinstance(data, (bool, int, float)):
        raise RecordingError(f"{path}: {type(data).__name__} is not JSON")


class Recorder:
    def __init__(self, run: str, clock=None, canaries=(), name: str = "recording.jsonl"):
        self.run = run
        self.path = os.path.join(run, name)
        self.clock = clock
        self.canaries = [c for c in canaries if c]
        os.makedirs(run, exist_ok=True)

    def emit(self, event: str, item: str | None = None, data: dict | None = None, source: str = "world",
             at: float | None = None) -> dict:
        if not TYPE.match(event or ""):
            raise RecordingError(f"{event!r}: not an event type")
        if event.startswith(OWN):
            raise RecordingError(f"{event}: types under {', '.join(OWN)} are ergostat's own")
        data = dict(data or {})
        check_data(data)
        if at is None:
            if self.clock is None:
                raise RecordingError("no time: give at= or a clock")
            at = self.clock.now_at()
        line = {"at": float(at), "event": event, "source": source}
        if item:
            line["item"] = item
        line["data"] = data
        s = json.dumps(line)
        for c in self.canaries:
            if c in s:
                raise RecordingError(f"{event} on {item}: holds a canary; refused")
        with open(self.path, "a") as f:
            f.write(s + "\n")
        return line

    def world(self, what: str, **data) -> None:
        """The world's hidden log: what only the grader may know."""
        p = os.path.join(self.run, "truth", "world.jsonl")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        at = self.clock.now_at() if self.clock else None
        with open(p, "a") as f:
            f.write(json.dumps({"at": at, "what": what, **data}) + "\n")

    def finish(self) -> int:
        """Put the recording in time order (stable: same-time events keep their order); returns its length."""
        return sort_recording(self.path)


def read(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(x) for x in f if x.strip()]


def sort_recording(path: str) -> int:
    ev = read(path)
    ev.sort(key=lambda e: e["at"])
    with open(path, "w") as f:
        for e in ev:
            f.write(json.dumps(e) + "\n")
    return len(ev)
