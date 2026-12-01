"""Metric samples a sensor prints (SPEC §6, *Metric samples*): free series, under their own names and labels, beside
the model's own.

A sensor with ``metrics:`` (a ``run`` or a daemon-read one on a part; or a collector, a program block with
``metrics:``, the sensor with no part) may print, beside its number or instead of it, samples in either form:

- Prometheus's text exposition format, one sample a line: ``name{label="v",...} value [timestamp_ms]``, with ``#
  HELP`` and ``# TYPE`` lines (and any other ``#`` comment) accepted and passed over, so a program that already speaks
  it runs unchanged;
- a JSON line ``{"metric": NAME, "labels": {...}, "value": V, "at": EPOCH}`` (``labels`` and ``at`` optional), for
  symmetry with ergostat's other lines.

Each sample is written to the metrics store under its own name and labels, with ``project`` and ``ergostat_sensor``
(who wrote it: ``STOCK.SENSOR``, or the collector block's name), so every PromQL panel, the Query page and its
suggestions read it, and it can be found and deleted by who wrote it. Labels are no longer bounded by the model, so
they are bounded here (NOTES.md, 2026-12-01): a valid name, never ``ergostat_`` (the engine's own) nor a name the
model's own metrics take; at most ``LABELS_MOST`` labels, each value at most ``VALUE_MOST`` characters, never
``project``, ``series``, ``ergostat_sensor`` or ``__...``; a finite value (NaN and ±Inf refused); a time no later than
a minute ahead; at most ``rate`` samples a second and ``series`` live series (one written in the last ``LIVE``) per
sensor. Past the series cap, a new series is dropped and the engine's fault ``metrics/WHO`` says so (cleared once its
live series are under the cap again); what is refused is said as a ``sensor.refused`` about the sensor, at most once
a minute, with how many and why. Nothing is dropped silently."""

from __future__ import annotations

import json
import math
import re
import threading
import time
from typing import NamedTuple

MARK = "ergostat_sensor"            # the label saying which sensor (or collector) wrote a free series
RESERVED = {"project", "series", MARK}
NAME = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*")
LABEL = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
NAME_MOST = 200
LABELS_MOST = 30
VALUE_MOST = 256
SERIES_MOST = 2000                  # live series per sensor, unless its metrics: series: says
RATE_MOST = 1000.0                  # samples a second per sensor, unless its metrics: rate: says
LIVE = 3600.0                       # a series written within this long counts toward the cap
AHEAD = 60.0                        # a sample's time may be this far ahead of the clock, no further
SAY_EVERY = 60.0                    # refusals said at most this often per sensor

_SAMPLE = re.compile(r"([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(\{.*\})?\s+(\S+)(?:\s+(-?\d+))?\s*")
_PAIR = re.compile(r'\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:[^"\\]|\\.)*)"\s*(,|$)')


class Sample(NamedTuple):
    name: str
    labels: dict
    value: float
    at: float | None


class Refused(Exception):
    pass


def _number(s: str) -> float:
    try:
        v = float(s)
    except ValueError:
        raise Refused(f"{s[:40]!r} is not a number") from None
    if math.isnan(v) or math.isinf(v):
        raise Refused("NaN and Inf are refused: a value is a finite number")
    return v


def _unescape(v: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "\\": "\\", '"': '"'}.get(m.group(1), "\\" + m.group(1)), v)


def _labels(body: str) -> dict:
    inner = body[1:-1].strip()
    out: dict[str, str] = {}
    pos = 0
    while pos < len(inner):
        m = _PAIR.match(inner, pos)
        if m is None:
            raise Refused(f"labels not in shape {{name=\"value\",...}}: {body[:80]!r}")
        if m.group(1) in out:
            raise Refused(f"label {m.group(1)} given twice")
        out[m.group(1)] = _unescape(m.group(2))
        pos = m.end()
        if not m.group(3):
            break
    if inner[pos:].strip():
        raise Refused(f"labels not in shape {{name=\"value\",...}}: {body[:80]!r}")
    return out


def is_sample(text: str) -> bool:
    """Whether a printed line is meant as a metric sample (or a ``#`` line of the exposition format): never a bare
    number, never a JSON line without ``metric``."""
    t = text.strip()
    if not t:
        return False
    if t.startswith("#"):
        return True
    if t.startswith("{"):
        try:
            obj = json.loads(t)
        except ValueError:
            return False
        return isinstance(obj, dict) and "metric" in obj
    m = NAME.match(t)
    if not m:
        return False
    words = t.split()
    try:
        float(words[0])
        return False                                   # (a bare number: a reading, never a sample)
    except ValueError:
        pass
    if t[m.end():m.end() + 1] == "{":                  # name{...: meant as one, in shape or not
        return True
    if len(words) not in (2, 3):                       # (text: "the count is 3" is not a sample)
        return False
    try:
        float(words[1])
        return True
    except ValueError:
        return False


def parse_line(text: str) -> Sample | None:
    """One line as a sample: None for a ``#`` line (HELP, TYPE or a comment), ``Refused`` (why) when it is meant as one
    and is not in shape."""
    t = text.strip()
    if t.startswith("#"):
        return None
    if t.startswith("{"):
        try:
            obj = json.loads(t)
        except ValueError:
            raise Refused("not JSON") from None
        return parse_json(obj)
    m = _SAMPLE.fullmatch(t)
    if m is None:
        raise Refused(f"not a sample: name{{label=\"value\",...}} value [timestamp_ms]: {t[:80]!r}")
    labels = _labels(m.group(2)) if m.group(2) else {}
    at = int(m.group(4)) / 1000.0 if m.group(4) else None
    return Sample(m.group(1), labels, _number(m.group(3)), at)


def parse_json(obj: dict) -> Sample:
    name, labels, value, at = obj.get("metric"), obj.get("labels") or {}, obj.get("value"), obj.get("at")
    if not isinstance(name, str):
        raise Refused("metric: a name")
    if not isinstance(labels, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in labels.items()):
        raise Refused("labels: an object of names to text")
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise Refused("value: a number")
    v = _number(str(value)) if isinstance(value, str) else _number(repr(float(value)))
    if at is not None and (isinstance(at, bool) or not isinstance(at, int | float) or not math.isfinite(at)):
        raise Refused("at: epoch seconds")
    extra = set(obj) - {"metric", "labels", "value", "at", "sensor"}
    if extra:
        raise Refused(f"a sample line holds metric, labels, value and at, not {', '.join(sorted(extra))}")
    return Sample(name, dict(labels), v, float(at) if at is not None else None)


def parse(text: str) -> tuple[list[Sample], list[tuple[str, str]], list[str]]:
    """A program's output: its samples, the sample lines refused (line, why), and every other line (its number, its
    events), in order."""
    got, refused, rest = [], [], []
    for line in text.splitlines():
        if not is_sample(line):
            rest.append(line)
            continue
        try:
            s = parse_line(line)
        except Refused as e:
            refused.append((line[:200], str(e)))
            continue
        if s is not None:
            got.append(s)
    return got, refused, rest


def conf(raw) -> dict | None:
    """A ``metrics:`` setting as compiled: None (off), or ``{series, rate}``."""
    if raw in (None, False):
        return None
    if raw is True:
        return {"series": SERIES_MOST, "rate": RATE_MOST}
    return {"series": int(raw.get("series", SERIES_MOST)), "rate": float(raw.get("rate", RATE_MOST))}


class Sink:
    """One sensor's (or collector's) samples, checked and written: ``take(samples, refused)``. Thread-safe."""

    def __init__(self, p, who: str, conf: dict, taken=lambda: set(), fault=None, said=None, clock=time.time):
        self.p, self.who, self.conf, self.taken, self.clock = p, who, conf, taken, clock
        self.fault = fault or (lambda who, why: None)      # (who, why): the cap reached; (who, None): under it again
        self.said = said or (lambda who, why, n: None)     # (who, why, n): samples refused, said
        self.lock = threading.Lock()
        self.live: dict[tuple, float] = {}                # each series → when it was last written
        self.window = (0.0, 0)                            # (this second, samples in it)
        self.refused: dict[str, int] = {}                 # why → how many, since last said
        self.example: dict[str, str] = {}
        self.said_at = 0.0
        self.capped = False

    def _check(self, s: Sample, now: float) -> str | None:
        if len(s.name) > NAME_MOST or not NAME.fullmatch(s.name):
            return "a metric's name is letters, digits, _ and :, not starting with a digit"
        if s.name.startswith("ergostat_"):
            return "ergostat_ names are the engine's own"
        if s.name in self.taken():
            return f"{s.name} is a name the model's own metrics take (metric-clash)"
        if len(s.labels) > LABELS_MOST:
            return f"more than {LABELS_MOST} labels"
        for k, v in s.labels.items():
            if not LABEL.fullmatch(k) or k.startswith("__") or k in RESERVED:
                return f"label {k[:40]}: a name, never __..., project, series or {MARK}"
            if len(v) > VALUE_MOST:
                return f"label {k}'s value is over {VALUE_MOST} characters"
        if s.at is not None and s.at > now + AHEAD:
            return "its time is ahead of the clock"
        return None

    def take(self, samples: list[Sample], refused: list[tuple[str, str]] = ()) -> int:
        """Checks and writes ``samples`` (``refused``: lines the parse refused, said with the rest). How many were
        written."""
        now = self.clock()
        rows = []
        with self.lock:
            for line, why in refused:
                self._refuse(why, line)
            sec, n = self.window
            if int(now) != sec:
                sec, n = int(now), 0
            if len(self.live) > self.conf["series"]:      # (a cap lowered, or old ones aged out: forget the old)
                self._age(now)
            hit = False
            for s in samples:
                why = self._check(s, now)
                if why:
                    self._refuse(why, s.name)
                    continue
                if n >= self.conf["rate"]:
                    self._refuse(f"more than {self.conf['rate']:g} samples a second", s.name)
                    continue
                key = (s.name, tuple(sorted(s.labels.items())))
                if key not in self.live and len(self.live) >= self.conf["series"]:
                    self._age(now)
                    if len(self.live) >= self.conf["series"]:
                        self._refuse(f"over its {self.conf['series']} live series: a new series dropped", s.name)
                        hit = True
                        if not self.capped:
                            self.capped = True
                            self.fault(self.who, f"metric samples of {self.who}: over its {self.conf['series']} live "
                                                 f"series; new series are dropped (raise metrics: series:, or fewer "
                                                 f"label values)")
                        continue
                self.live[key] = now
                n += 1
                rows.append(({"__name__": s.name, **s.labels, MARK: self.who}, s.at if s.at is not None else now,
                             s.value))
            self.window = (sec, n)
            if self.capped and not hit and len(self.live) < self.conf["series"]:
                self.capped = False
                self.fault(self.who, None)
            say = self._said(now)
        if rows:
            self.p.measurements.add_free(rows)
        for why, k in say:
            self.said(self.who, why, k)
        return len(rows)

    def _age(self, now: float) -> None:
        self.live = {k: t for k, t in self.live.items() if t > now - LIVE}

    def _refuse(self, why: str, example: str) -> None:
        self.refused[why] = self.refused.get(why, 0) + 1
        self.example.setdefault(why, example)

    def _said(self, now: float) -> list[tuple[str, int]]:
        if not self.refused or now - self.said_at < SAY_EVERY:
            return []
        self.said_at = now
        out = [(f"{k} metric sample(s) refused: {why} (e.g. {self.example.get(why, '')[:80]})", k)
               for why, k in self.refused.items()]
        self.refused, self.example = {}, {}
        return out

    def flush_said(self) -> None:
        """What was refused and not said yet, said now (ergostat stopping, a test)."""
        with self.lock:
            self.said_at = 0.0
            say = self._said(self.clock())
        for why, k in say:
            self.said(self.who, why, k)
