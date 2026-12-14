"""The event record as dyninfer reads it: one pass over the events, each kept as its time, its family (source and
type) and its numeric values (every number under ``data``, by path), and the materializations' members folded into each
object's moves. Values only: no field's name is ever read for its meaning, so the inference is the same name-blind.

``Series`` is a level kept as its changes (sorted times and the running level after each), read at any time by bisection:
the stocks, the readings and the decision fields are all ``Series``. Standard library only."""

from __future__ import annotations

import math
from bisect import bisect_right

LEAST_STATES = 2                 # a materialization with fewer distinct states holds no stock (it is about no change)
CLOCK = 300.0                    # the time scale the thresholds in seconds were set for: work that waits minutes
LEAST_EXITS = 10                 # exits from a state before its dwell says anything of the record's time scale
LEFT = 0.2                       # a state left by fewer of its entries than this is an end, not a stay
SCALE_MIN = 0.01                 # the record's clock read at most this many times faster than ``CLOCK``


def dwell_scale(materializations: list[dict], cut: float) -> tuple[float, float | None]:
    """The record's own time scale against the one dyninfer's thresholds in seconds assume (``CLOCK``): the slowest
    median dwell of a state (``LEAST_EXITS`` stays at least, up to ``cut``), over ``CLOCK``, at most
    1. A render farm run ten times faster holds its renders 36 s, not six minutes: a state held under a minute is then
    still a stock, a valve's events follow its controller within a second, and its sensor's lags are seconds. A
    system whose slowest work waits minutes or longer keeps every threshold as it was (the scale is never above 1).
    ``(scale, the slowest median dwell or None)``.

    Only a lifecycle's states say it: a state its objects come back to (half its entries or more a return: an
    attribute log whose "state" is the kind of its last event, a Deployment read again by its metrics each minute, an
    agent's busy and idle in turn) holds them only until the next of their events, of whatever kind, and is left out:
    aws-sim's kinds of event a few seconds apart read its record 77 times faster than it is, and no valve was ever
    near enough its controller's record to be its valve. A stay not over at the record's end counts as long as it has
    lasted (a lower bound), in a state objects leave (a fifth of its entries left it at least: else an end, a finished
    job's): the states objects stay in are the slow ones, and left out they read a record of pods
    living hours by the seconds a pod waits to be registered as a target."""
    import statistics
    slowest = None
    end = cut if cut is not None else max((xs[-1][0] for p in materializations for xs in p["objects"].values() if xs),
                                          default=None)
    for p in materializations:
        stays: dict[str, list[float]] = {}
        open_: dict[str, list[float]] = {}
        entries: dict[str, int] = {}
        returns: dict[str, int] = {}
        for xs in p["objects"].values():
            if not xs:
                continue
            since, cur = xs[0][0], xs[0][1]
            seen = {cur}
            entries[cur] = entries.get(cur, 0) + 1
            for u, s2, _ in xs[1:]:
                if u > cut:
                    break
                if s2 != cur:                       # (left the state it entered at ``since``)
                    stays.setdefault(cur, []).append(u - since)
                    since, cur = u, s2
                    entries[cur] = entries.get(cur, 0) + 1
                    if cur in seen:
                        returns[cur] = returns.get(cur, 0) + 1
                    seen.add(cur)
            if end is not None and since <= end:   # (still in it: held at least this long, a stay not yet over)
                open_.setdefault(cur, []).append(end - since)
        for s in set(stays) | set(open_):
            left = stays.get(s) or []
            if returns.get(s, 0) >= 0.5 * entries.get(s, 1) or len(left) < LEFT * entries.get(s, 1):
                continue                            # (one returned to, or an end its objects stay in: no time scale)
            v = left + (open_.get(s) or [])
            if len(v) >= LEAST_EXITS:
                m = statistics.median(v)
                slowest = m if slowest is None or m > slowest else slowest
    if not slowest:
        return 1.0, None
    return max(SCALE_MIN, min(1.0, slowest / CLOCK)), slowest


ONE_LIST = True         # a list of one map read as that map (``[0]``): an autoscaler's one metric, its target and reading


def numbers(data, prefix: str = "") -> dict[str, float]:
    """Every number in an event's ``data``, by its dotted path (booleans and numbers inside lists left out, but a list
    of one map, read as ``path[0]``: an autoscaler's ``status.currentMetrics``, its one metric's reading)."""
    out: dict[str, float] = {}
    if not isinstance(data, dict):
        return out
    for k, v in data.items():
        p = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, int | float):
            if math.isfinite(float(v)):
                out[p] = float(v)
        elif isinstance(v, dict):
            out.update(numbers(v, p))
        elif ONE_LIST and isinstance(v, list) and len(v) == 1 and isinstance(v[0], dict):
            out.update(numbers(v[0], f"{p}[0]"))
    return out


def texts(data, prefix: str = "", depth: int = 0) -> dict[str, str]:
    """Every short text in an event's ``data``, by its dotted path (lists left out), four levels deep at most."""
    out: dict[str, str] = {}
    if not isinstance(data, dict) or depth > 4:
        return out
    for k, v in data.items():
        p = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, str) and 0 < len(v) <= 80:
            out[p] = v
        elif isinstance(v, dict):
            out.update(texts(v, p, depth + 1))
    return out


class Series:
    """A level over time from its changes: ``add(t, d)`` in any order, then ``at(t)`` (the level after every change at
    or before ``t``). ``initial`` is the level before the first change."""

    __slots__ = ("pts", "times", "cum", "initial")

    def __init__(self, initial: float = 0.0):
        self.pts: list[tuple[float, float]] = []
        self.times: list[float] = []
        self.cum: list[float] = []
        self.initial = float(initial)

    def add(self, t: float, d: float) -> None:
        self.pts.append((float(t), float(d)))
        self.times = []

    def _built(self) -> None:
        if self.times or not self.pts:
            return
        self.pts.sort(key=lambda p: p[0])
        lv, ts, cs = self.initial, [], []
        for t, d in self.pts:
            lv += d
            ts.append(t)
            cs.append(lv)
        self.times, self.cum = ts, cs

    def at(self, t: float) -> float:
        self._built()
        i = bisect_right(self.times, t)
        return self.cum[i - 1] if i else self.initial

    def at_all(self, ts) -> list[float]:
        """``[self.at(t) for t in ts]``, the same numbers, without a call each."""
        self._built()
        times, cum, first = self.times, self.cum, self.initial
        out = []
        for t in ts:
            i = bisect_right(times, t)
            out.append(cum[i - 1] if i else first)
        return out

    def levels(self) -> list[list[float]]:
        """The level as points ``[[t, level]]`` (the bench's format), the initial level a second before the first."""
        self._built()
        if not self.times:
            return [[0.0, self.initial]]
        return [[self.times[0] - 1.0, self.initial]] + [[t, v] for t, v in zip(self.times, self.cum)]

    def grid(self, t0: float, step: float, n: int) -> list[float]:
        """The level at the end of each of ``n`` bins from ``t0``, in one walk."""
        self._built()
        out, k, v = [], 0, self.initial
        for b in range(n):
            end = t0 + (b + 1) * step
            while k < len(self.times) and self.times[k] < end:
                v = self.cum[k]
                k += 1
            out.append(v)
        return out


class Held:
    """A sampled value (a reading, a decision's field) held between its samples: ``at(t)`` is the newest sample at or
    before ``t`` (None before the first)."""

    __slots__ = ("times", "vals")

    def __init__(self, pts: list[tuple[float, float]]):
        pts = sorted(pts, key=lambda p: p[0])
        self.times = [p[0] for p in pts]
        self.vals = [p[1] for p in pts]

    def at(self, t: float) -> float | None:
        i = bisect_right(self.times, t)
        return self.vals[i - 1] if i else None

    def at_all(self, ts) -> list[float | None]:
        """``[self.at(t) for t in ts]``, the same values, without a call each."""
        times, vals = self.times, self.vals
        out = []
        for t in ts:
            i = bisect_right(times, t)
            out.append(vals[i - 1] if i else None)
        return out


SHARED = True          # builds of one record share what reads alike (``fingerprint``); False: each made afresh (the tests)


def fingerprint(rec, x, memo: dict) -> int | None:
    """A token for what ``x`` (a ``Series`` or a ``Held``) reads as, whole: two of them alike are read alike at every
    time and get the same token in one ``memo`` (a build's, ``Record.memo``), so a result computed from one is the
    other's. None for anything else: never shared. Kept on the record by the object, for the build it lives in (each
    object's level hashed once)."""
    if not SHARED:
        return None
    if x is None:
        return 0
    fps = rec.__dict__.setdefault("_fps", {})
    got = fps.get(id(x))
    if got is not None and got[0] is x:
        return got[1]
    if isinstance(x, Series):
        x._built()
        fp = ("S", x.initial, tuple(x.times), tuple(x.cum))
    elif isinstance(x, Held):
        fp = ("H", tuple(x.times), tuple(x.vals))
    else:
        return None
    ids = memo.setdefault("fingerprints", {})
    tok = ids.setdefault(fp, len(ids) + 1)
    fps[id(x)] = (x, tok)
    return tok


def binned(times: list[float], qty: list[float] | None, t0: float, step: float, n: int) -> list[float]:
    out = [0.0] * n
    for i, t in enumerate(times):
        b = int((t - t0) // step)
        if 0 <= b < n:
            out[b] += qty[i] if qty is not None else 1.0
    return out


REST = True            # a materialization's kind holding objects' events and others alike: the others a family of their own
REST_LEAST = 24        # ... of this many events at least


def kinds_of(events: list[dict], materializations: list[dict]) -> dict:
    """``{event id: "materialization.kind"}`` for the events of a family (source and type) the model's materializations read as
    several kinds of event (``kinds``: an event's kind, as the materialization's fold took it): Kubernetes' one watch stream
    holds its pods, its Deployments, its autoscalers and the controllers' Events, and a controller's decisions (an
    autoscaler's rescales) are a family of their own only when told from the rest. A family read as one kind, or none,
    is left whole. The kinds are the model's own, never a field's name read here."""
    label: dict = {}
    for p in materializations:
        for eid, k in (p.get("kinds") or {}).items():
            if k:
                label.setdefault(eid, f"{p.get('name')}.{k}")
    if not label:
        return {}
    seen: dict = {}
    for e in events:
        seen.setdefault((e.get("source"), e.get("type")), set()).add(label.get(e["id"]))
    split = {f for f, ks in seen.items() if len(ks) >= 2}
    return {e["id"]: label[e["id"]] for e in events if e["id"] in label and (e.get("source"), e.get("type")) in split}


BORROWED_ONCE = 0.9              # a family another materialization's objects each see once (a step of their lifecycle)...
BORROWED_MANY = 0.5              # ... that this share of this materialization's objects see again and again
HOME = 0.8                       # the share of entries into the borrowed states from one state of its own: their home


def phase(rp: dict, materializations: list[dict], members: dict, fam: dict) -> None:
    """A materialization's states set by events it borrows (``rp["phases"]``, its objects' moves merged in place): a family
    that is a step of another materialization's objects' lives (each of them sees it once: an item started, then done)
    while this materialization's objects see it again and again (each agent starts and finishes many items) is about the
    other's objects, naming this one. The states only such events set (an agent's ``started``, ``done``) are its
    activity within a phase it entered by an event of its own (``on``), never a stock of their own: the phase is one
    state, ``on+started+done``, which objects enter and leave as the phase's states say. Each move keeps the states it
    was between (``rp["orig"]``: event id -> its own state), so a flow into or out of the phase is sensed by them.
    Nothing when the borrowed states are entered from several of its own states (no one phase), or are all it has."""
    name = rp["name"]
    objs = rp["objects"]
    if len(rp["states"]) < 3 or len(objs) < 2:
        return
    seen: dict = {}                              # family -> object -> times, in this materialization
    for o, xs in objs.items():
        for _, _, eid in xs:
            f = fam.get(eid)
            seen.setdefault(f, {}).setdefault(o, 0)
            seen[f][o] += 1
    borrowed = set()
    for f, per in seen.items():
        if len(per) < 2 or sum(1 for k in per.values() if k >= 2) < BORROWED_MANY * len(per):
            continue
        for q in materializations:
            if q["name"] == name:
                continue
            mine = members.get(q["name"]) or {}
            per_q: dict = {}
            for o2, ys in q["objects"].items():
                for _, _, eid in ys:
                    if fam.get(eid) == f and eid in mine:
                        per_q[o2] = per_q.get(o2, 0) + 1
            if len(per_q) >= 3 and sum(1 for k in per_q.values() if k == 1) >= BORROWED_ONCE * len(per_q):
                borrowed.add(f)
                break
    if not borrowed:
        return
    by_state: dict = {}                          # state -> [borrowed setting events, all setting events]
    for xs in objs.values():
        for _, s, eid in xs:
            c = by_state.setdefault(s, [0, 0])
            c[0] += fam.get(eid) in borrowed
            c[1] += 1
    lent = {s for s, (b, n) in by_state.items() if b >= 0.95 * n}
    if not lent or len(lent) >= len(rp["states"]) - 1:
        return
    homes: dict = {}
    for xs in objs.values():
        prev = None
        for _, s, _ in xs:
            if s in lent and prev is not None and prev not in lent:
                homes[prev] = homes.get(prev, 0) + 1
            if s != prev:
                prev = s
    if not homes:
        return
    home, k = max(homes.items(), key=lambda kv: kv[1])
    if k < HOME * sum(homes.values()):
        return
    order = [home] + sorted(lent)
    label = "+".join(order)
    orig: dict = {}
    for o, xs in objs.items():
        ys = []
        for t, s, eid in xs:
            orig[eid] = s
            ys.append((t, label if s in order else s, eid))
        objs[o] = ys
    rp["states"] = sorted({s for s in rp["states"] if s not in order} | {label})
    rp["phases"] = {label: order}
    rp["orig"] = orig


class Record:
    """The events (time order), their families and numbers, and the materializations' objects' moves.

    ``cut``: the newest time inference may learn from (None: all of it). What is after it is observed (a stock's level
    is what the events say it was) but never fitted."""

    def __init__(self, events: list[dict], materializations: list[dict], cut: float | None = None):
        evs = sorted(events, key=lambda e: float(e["time"]))
        self.times: list[float] = []
        self.fam: dict[str, tuple] = {}
        self.when: dict[str, float] = {}
        self.nums: dict[str, dict[str, float]] = {}
        self.by_fam: dict[tuple, list[str]] = {}
        self.data: dict[str, dict] = {}            # each event's data (a reference, never copied): its words, read
        sub = kinds_of(evs, materializations)           # by what keys a value per object (``loops.handed_values``)
        for e in evs:
            eid, t = e["id"], float(e["time"])
            f = (e.get("source"), e.get("type"))
            if sub.get(eid):
                f = (*f, sub[eid])
            self.times.append(t)
            self.fam[eid] = f
            self.when[eid] = t
            if isinstance(e.get("data"), dict):
                self.data[eid] = e["data"]
            n = numbers(e.get("data"))
            if n:
                self.nums[eid] = n
            self.by_fam.setdefault(f, []).append(eid)
        self.t0 = self.times[0] if self.times else 0.0
        self.t1 = self.times[-1] if self.times else 0.0
        self.cut = self.t1 if cut is None else float(cut)
        self.materializations: list[dict] = []          # the stateful ones: {"name", "objects": {obj: [(t, state, eid)]}}
        object_fams: set = set()
        lives: set = set()                         # the events of the objects of a materialization with states
        own: dict = {}
        for p in materializations:
            objs: dict = {}
            states: set = set()
            for eid, of in (p.get("members") or {}).items():
                t = self.when.get(eid)
                if t is None:
                    continue
                for o, s in (of or {}).items():
                    if s is None:
                        continue
                    objs.setdefault(str(o), []).append((t, str(s), eid))
                    states.add(str(s))
            if len(states) < LEAST_STATES:
                continue
            for xs in objs.values():
                xs.sort(key=lambda x: (x[0], x[2]))
            self.materializations.append({"name": str(p.get("name")), "objects": objs, "states": sorted(states)})
            own[str(p.get("name"))] = p.get("members") or {}
            for eid, of in (p.get("members") or {}).items():
                if eid in self.fam and any(s is not None for s in (of or {}).values()):
                    object_fams.add(self.fam[eid])
            lives.update(e for e in (p.get("members") or {}) if e in self.fam)
        if REST:
            # (a kind of a materialization's that takes objects' events and records no object's life is made of alike, a
            #  Deployment materialization's catch-all `other`: the pods' Events and the HPAs' records; the records apart, a
            #  family of their own, so a controller among them is read as one)
            for f in [f for f in self.by_fam if len(f) == 3 and f in object_fams]:
                rest = [e for e in self.by_fam[f] if e not in lives]
                if len(rest) < REST_LEAST or len(rest) == len(self.by_fam[f]):
                    continue
                g = (*f[:2], f"{f[2]}-rest")
                self.by_fam[f] = [e for e in self.by_fam[f] if e in lives]
                self.by_fam[g] = rest
                for e in rest:
                    self.fam[e] = g
        self.object_fams = object_fams
        for rp in self.materializations:
            phase(rp, self.materializations, own, self.fam)
        self.scale, self.slowest_dwell = dwell_scale(self.materializations, self.cut)
        self.other_fams = [f for f in self.by_fam if f not in object_fams]

    def secs(self, s: float) -> float:
        """A threshold of ``s`` seconds (set for work that waits minutes) on this record's own clock (``scale``)."""
        return s * getattr(self, "scale", 1.0)

    def span(self) -> float:
        return max(1.0, self.cut - self.t0)

    def train(self, t: float) -> bool:
        return t <= self.cut

    def field(self, fam: tuple, path: str, train_only: bool = False, eids: bool = False) -> list[tuple]:
        """A family's values of one path, ``(time, value)`` in time order (``(time, value, event id)`` with ``eids``)."""
        out = []
        for eid in self.by_fam.get(fam, []):
            v = self.nums.get(eid, {}).get(path)
            if v is not None and (not train_only or self.when[eid] <= self.cut):
                out.append((self.when[eid], v, eid) if eids else (self.when[eid], v))
        return out

    def words(self, fam: tuple, most: int = 40) -> dict[str, dict[str, str]]:
        """A family's text fields that may name its objects (carried by nine events of ten, two to ``most`` values,
        some repeated): ``{path: {event id: value}}`` (kept: read, never changed)."""
        cache = self.__dict__.setdefault("_words", {})
        if (fam, most) in cache:
            return cache[(fam, most)]
        ids = self.by_fam.get(fam, [])
        got: dict[str, dict[str, str]] = {}
        for eid in ids:
            for p, v in texts(self.data.get(eid)).items():
                got.setdefault(p, {})[eid] = v
        out = {}
        for p, vs in got.items():
            k = len(set(vs.values()))
            if len(vs) >= 0.9 * len(ids) and 2 <= k <= most and k < len(vs):
                out[p] = vs
        cache[(fam, most)] = out
        return out

    def paths(self, fam: tuple) -> dict[str, int]:
        """Each numeric path of a family and how many of its events carry it."""
        out: dict[str, int] = {}
        for eid in self.by_fam.get(fam, []):
            for p in self.nums.get(eid, {}):
                out[p] = out.get(p, 0) + 1
        return out
