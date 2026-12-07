"""Per-object loop shapes: controllers found as shapes on the object graph, not as regressions over pooled levels
(docs/proposals/per-object-loops.md). Name-blind: values, value shapes and timing are read, never a field's, type's or
source's name for its meaning. Standard library only.

Three shapes, each a claim with its evidence and a null it had to beat (invariant 11: everything here is inferred):

- **convergence** (``convergence``): for a child type whose records name a parent object (an O2O reference), the live
  children of each parent against each whole-number field of the parent's records: after the field changes to v, do
  that parent's live children reach v? Kept when they do far more often than another parent's children do (the
  null), and the field *leads* (the children were not already at v as it changed): the field is the setpoint, the count
  the sensor, the children made and removed the valve (a ReplicaSet's live pods reaching its spec.replicas). Fields
  that change together are one class. A field that sits at the count of the children *in one state* (twice as close,
  or closer, as it sits at the live count: ``COUNTED``) reads what the children are, never what the parent wants
  (round 9's ``counted``: a ReplicaSet's readyReplicas is what it saw); of the rest, the setpoint is the one the live
  children sit at between its changes (the least steady-state error, a regulator's mark), then the one no other leads
  (a field that mostly takes values another took shortly before reads the result), then the most changes.
- **per-object law** (``object_laws``): in one family of objects, a number that moves within an object (its own
  field, or how many objects naming it live or are made: a controller that leaves no decision record shows only
  there) scored as a controller's decision by ``hazard`` on rows one a record of each object, against every other
  number of its record: kept when its law (any of the hazard's forms: a line, a line on the error from a field, a
  velocity PI, the HPA's ratio ...) beats persistence, momentum, every copy and the sensor shifted within each object,
  holds still more than what it reads (``HOLDS``), and is not refuted by its closure (does the decision move its
  reading back: ``_granger``; shown, or said untested). It replaces round 12's scaler law, which had one form, the
  Kubernetes HPA's.
- **reaction** (``reactions``): "B follows A on the same object within w": a categorical value A (an event reason, a
  status, a flag) that happens to few of the objects it names (no lifecycle step), followed on the same object (or
  one it references) by another value B, far more often than when A's times are shifted at random (the shuffled
  triggers: ``SHUFFLES`` circular shifts, an empirical p-value). One loop per trigger class (triggers that come
  together are one), its reactions listed, the first to land its valve (a kubelet restarting an OOMKilled
  container, the node controller evicting a NotReady node's pods).

``find(events)`` runs all three over ``[{"source", "type", "time", "data"}]`` and returns ``{"objects", "convergence",
"laws", "scalers" (empty: kept for older readers), "reactions"}``; each finding carries ``says``, one sentence a person can check. Cost: linear in the events
for the index; convergence and the laws are bounded by the fields (``FIELDS_MOST``) and the changes; reactions by
``ATOMS_MOST`` candidate triggers, each tested against the reactions sharing an object with it."""

from __future__ import annotations

import math
import random
import statistics
import re

from . import stats
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict

ISO = re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d")
# Each constant's principle (round 14, report §3.3), by kind. **Test**: a test's level, the model's one false
# discovery rate (``claims.Q``) or what follows from it. **Cost**: a bound on work, never on what is found; past it a
# thing is not looked at, and that is said. **Definition**: what a word means here, before any record is read.
# **Share**: a plain majority or near-all, written as such. Values were not changed in round 14; four (marked
# *aws*) were chosen while looking at aws-sim, and their principle is stated after the fact.
PRESENT = 0.9            # share: a path in nearly all of a family's records is the family's (one in ten may lack it)
SPLIT_MIN = 0.2          # share: a discriminator splits a family when its groups' schemas differ by a fifth (1 - Jaccard)
WITHIN = 600.0           # aws: convergence's children reach the new value within ten minutes (a controller's pass and a
#                          start-up; principle: longer than the slowest act it is meant to see, shorter than a record's
#                          setpoint stays put)
SHARE_MIN = 0.5          # share: a majority of the field's changes reached
OVER_NULL = 0.3          # aws: reached this much more often than another parent's children (an effect size; the null
#                          is another parent, not a p-value: see the report's §5)
LEADS = 0.3              # share: the children were already at the value before it changed in under a third of changes
#                          (else the field reads the children, it does not lead them)
CHANGES_MIN = 8          # test: ``LEAST``: the changes a half of the record must hold for the null to say anything
COUNTED = 0.5            # share: a field whose steady-state error to the children in one state is at most half its
#                          error to the live children reads that state (scale-free; round 14, counted)
STATES_MOST = 10         # definition: a child's state is a text or flag of at most this many values that changes in
#                          its life,
STATES_VARY = 0.2        # share: ... in a fifth of the children at least
FIELDS_MOST = 20         # cost: a record of more numbers than this is a reading's (metrics), not a decision's; not read
LEAST = 8                # test: decisions a loop needs at least (``loops.LEAST``: the hazard's halves)
Z_Q = 1.645              # test: a closure's t at least the one-sided normal quantile of ``claims.Q`` (0.05); as far the
#                          other way, and below its own rotations at ``Q``, refuted
ALIKE = 0.95             # definition: two numbers equal on this share of their records are one written twice
#                          (``hazard.COPY``)
HOLDS = 0.5              # share: a decision moves on at most half the rows its reading moves on (a controller holds its
#                          output between passes and inside its deadband; a number moving with its reading follows the
#                          world). Chosen before any run, not changed after
WINDOW = 3600.0          # cost: a reaction is looked for within an hour (its window is then fitted: ``SPREAD``)
RARE = 0.3               # share: a trigger happens to under a third of the objects of its kind (else a lifecycle step)
SHARE_REACT = 0.6        # share: B follows A on a clear majority of A's occurrences
OVER_SHUFFLED = 0.4      # aws: this much more than with A's times shifted at random (an effect size beside ``P_MAX``)
P_MAX = 0.02             # test: ``claims.Q`` over the few reaction pairs a trigger has (a Bonferroni-like 0.05 / 2.5)
SHUFFLES = 100           # test: enough circular shifts for a p of ``P_MAX`` to be resolved (1 / 101 < 0.02)
SPREAD = 4.0             # definition: a reaction's window is a few times its median lag (a lag's spread, not its tail)
SPREAD_MIN = 30.0        # definition: ... and at least half a minute (a record's clock is coarser below it)
LAG_MIN = 1.0            # definition: a reaction landing within a second of its trigger is one act written twice
TRIGGER_MIN = 3          # test: occurrences of a trigger before a shift null can say anything
ATOMS_MOST = 400         # cost: candidate triggers looked at, the commonest first
REGULAR_CV = 0.25        # definition: a reaction whose lags vary less than a quarter of their mean is a program's
CHAIN = 60.0             # definition: a trigger within a minute of another loop's reaction, on the same object, is that
#                          loop's valve acting (one controller's chain, not a second one)
STRONG_N = 5             # test: a reaction drafted as a loop: this many triggers at least (below it no p reaches Q),
STRONG_SHARE = 0.8       # share: ... followed nearly always (an answer, not a tendency),
STRONG_SHUFFLED = 0.05   # test: ... at most ``claims.Q`` of the time with its triggers shifted at random,
STRONG_COVERS = 0.1      # aws: ... on at most a tenth of the objects of its kind; else a candidate, asked about
SERIES_MIN = 10          # test: a named series' records before a flag in it is one (``LEAST`` and a margin)
CATEGORIES_MOST = 40     # definition: a path with more values than this is no category (an id, a name)
# (the scaler law's EXACT_MIN, COPY_MARGIN, ALIAS and UPS_MIN went with its one form, the HPA's: ``object_laws`` scores
# every form the hazard knows, ``ratio`` among them, against persistence, copies and shifts)


# ------------------------------------------------------------------------------------------------------- the index

def leaves(v, pre: str = "data"):
    """(path, value) of every leaf; a list's elements share the path with ``[]``."""
    if isinstance(v, dict):
        for k, x in v.items():
            yield from leaves(x, f"{pre}.{k}")
    elif isinstance(v, list):
        for x in v:
            yield from leaves(x, pre + "[]")
    else:
        yield pre, v


def flat(data) -> dict:
    """An event's leaves by path, the first element's for a list."""
    out: dict = {}
    for p, v in leaves(data or {}):
        out.setdefault(p, v)
    return out


def _schema_gap(groups: dict[str, list[dict]]) -> float:
    """How much the groups' schemas differ: 1 - the mean Jaccard of the path sets most of each group's records hold,
    weighted by the pairs' records."""
    sets = {}
    for v, fs in groups.items():
        c = Counter(p for f in fs for p in f)
        sets[v] = {p for p, n in c.items() if n >= 0.5 * len(fs)}
    vs = list(sets)
    tot = w = 0.0
    for i, a in enumerate(vs):
        for b in vs[i + 1:]:
            j = len(sets[a] & sets[b]) / max(1, len(sets[a] | sets[b]))
            n = len(groups[a]) * len(groups[b])
            tot += n * (1 - j)
            w += n
    return tot / w if w else 0.0


class Index:
    """The record as the shapes read it: each event's time, family and leaves; families split by the value whose
    groups have different schemas (a watch's kinds); each family's identifier path and objects; the O2O references
    between them."""

    def __init__(self, events: list[dict]):
        evs = sorted((e for e in events if isinstance(e.get("time"), int | float)), key=lambda e: e["time"])
        self.times = [float(e["time"]) for e in evs]
        self.flats = [flat(e.get("data")) for e in evs]
        base = [f"{e.get('source')}/{e.get('type')}" for e in evs]
        by = defaultdict(list)
        for i, b in enumerate(base):
            by[b].append(i)
        self.split: dict[str, str] = {}
        self.fam = list(base)
        for b, ix in by.items():
            best = None
            if len(ix) >= 10:
                cnt = Counter(p for i in ix for p, v in self.flats[i].items() if isinstance(v, str))
                for p, n in cnt.items():
                    if n < PRESENT * len(ix):
                        continue
                    vals = Counter(self.flats[i].get(p) for i in ix)
                    if not 2 <= len(vals) <= CATEGORIES_MOST:
                        continue
                    groups = defaultdict(list)
                    for i in ix[:5000]:
                        groups[self.flats[i].get(p)].append(self.flats[i])
                    gap = _schema_gap(groups)
                    if gap >= SPLIT_MIN and (best is None or gap > best[0]):
                        best = (gap, p)
            if best:
                self.split[b] = best[1]
                for i in ix:
                    self.fam[i] = f"{b}{{{self.flats[i].get(best[1])}}}"
        self.members: dict[str, list[int]] = defaultdict(list)
        for i, f in enumerate(self.fam):
            self.members[f].append(i)
        self.T0 = self.times[0] if self.times else 0.0
        self.T1 = self.times[-1] if self.times else 0.0
        self._objects()

    def _objects(self) -> None:
        """Each family's identifier path (a text leaf in nearly every record, recurring across records, the most
        distinct values of those; ties to the one other families mention most), its objects' records, and the
        references: a path of a child family whose values are mostly another family's object ids."""
        self.idpath: dict[str, str] = {}
        self.recs: dict[str, dict[str, list[int]]] = {}
        allvals: dict[str, set] = defaultdict(set)
        for i, f in enumerate(self.flats):
            for p, v in f.items():
                if isinstance(v, str):
                    allvals[v].add(self.fam[i])
        nrec: Counter = Counter()                    # how many records hold each text value, at any path
        for f in self.flats:
            for v in set(x for x in f.values() if isinstance(x, str)):
                nrec[v] += 1
        cands: dict[str, list] = {}
        self.alias: dict[str, list[str]] = {}
        self.occurrences: set[str] = set()
        for fm, ix in self.members.items():
            if len(ix) < 5:
                continue
            per = defaultdict(Counter)
            for i in ix:
                for p, v in self.flats[i].items():
                    if isinstance(v, str) and v and not ISO.match(v) and p != self.split.get(fm.split("{")[0]):
                        per[p][v] += 1
            # a family each of whose records carries its own generated id is a record of occurrences (an event about
            # objects, an API call): what it names are others' objects, and it holds none of its own. Its id is mostly
            # never seen again in any record (a pick, a request: an object's id recurs in its later records, in this
            # family or another, joined then left; an occurrence's does not, whatever it looks like)
            if any(sum(c.values()) >= PRESENT * len(ix) and len(c) >= 0.95 * sum(c.values()) and
                   sum(1 for v in c if nrec[v] == 1) >= 0.5 * len(c) and not _counter(c)
                   for c in per.values()):
                self.occurrences.add(fm)
            cs = []
            for p, c in per.items():
                n = sum(c.values())
                if n < PRESENT * len(ix) or len(c) < 3:
                    continue
                rec = sum(1 for v, k in c.items() if k >= 2)
                cross = sum(1 for v in c if len(allvals[v]) > 1) / len(c)
                # (an id recurs over its object's records; one other families name may be seen once in a short record:
                # generated, or one each record has its own, its object's other records in other families, as an
                # object recorded one family a step of its life is: joined, ready, left)
                if (rec < 0.5 * len(c) or len(c) > 0.9 * n) and \
                        not (cross >= 0.5 and (_idlike(c) >= 0.8 or len(c) >= PRESENT * n)):
                    continue
                cs.append(((_idlike(c) >= 0.8, len(c), cross), p, c))
            cs.sort(key=lambda x: x[0], reverse=True)
            if cs:
                cands[fm] = cs[0]
                # its aliases: other candidates one-to-one with it (a name beside a uid)
                p0 = cs[0][1]
                pairs = defaultdict(set)
                for i in ix:
                    f = self.flats[i]
                    if isinstance(f.get(p0), str):
                        for _k, q, _c in cs[1:]:
                            if isinstance(f.get(q), str):
                                pairs[q].add((f[p0], f[q]))
                self.alias[fm] = [q for q, pr in pairs.items() if len(pr) == len({a for a, _b in pr}) ==
                                  len({b for _a, b in pr})]
        # an id two families key by is the object of the one it is first seen in; a family whose ids are mostly
        # others' objects is about them (a watch's Events about pods and nodes), and holds no objects of its own
        self.about = {fm: p for fm, (_k, p, _c) in cands.items()}   # the object each family's records are about
        first: dict[str, tuple] = {}
        for fm, (_k, p, c) in cands.items():
            if fm in self.occurrences:
                continue
            for i in self.members[fm]:
                v = self.flats[i].get(p)
                if isinstance(v, str) and (v not in first or self.times[i] < first[v][0]):
                    first[v] = (self.times[i], fm)
        for fm, (_k, p, c) in cands.items():
            if fm in self.occurrences or sum(1 for v in c if first[v][1] != fm) > 0.6 * len(c):
                continue
            self.idpath[fm] = p
            objs = defaultdict(list)
            for i in self.members[fm]:
                v = self.flats[i].get(p)
                if isinstance(v, str) and first[v][1] == fm:
                    objs[v].append(i)
            self.recs[fm] = dict(objs)
        self.of: dict[str, str] = {}             # object id (or an alias of it) -> its family
        self.canon: dict[str, str] = {}          # an alias -> the object's id
        for fm, objs in self.recs.items():
            for o in objs:
                self.of.setdefault(o, fm)
                self.canon.setdefault(o, o)
        for fm, objs in self.recs.items():
            for q in self.alias.get(fm, ()):
                for o, r in objs.items():
                    v = self.flats[r[0]].get(q)
                    if isinstance(v, str) and v not in self.of:
                        self.of[v] = fm
                        self.canon[v] = o
        self.links: list[tuple[str, str, str]] = []      # (child family, parent family, path)
        for c, objs in self.recs.items():
            hits = Counter()
            for o, ix in objs.items():
                seen = set()
                for i in ix[:3]:
                    for p, v in self.flats[i].items():
                        if p == self.idpath[c] or not isinstance(v, str):
                            continue
                        P = self.of.get(v)
                        if P and P != c and (p, P) not in seen:
                            seen.add((p, P))
                            hits[(p, P)] += 1
            for (p, P), n in hits.items():
                if n >= 0.5 * len(objs) and n >= 5:
                    self.links.append((c, P, p))
        # each object's own records in any family (the records about it: an object recorded one family a step of its
        # life, joined, ready, left, has them all here)
        self.own: dict[str, list[int]] = defaultdict(list)
        for i, f in enumerate(self.flats):
            p = self.about.get(self.fam[i])
            v = f.get(p) if p else None
            if isinstance(v, str) and v in self.of:
                self.own[self.canon[v]].append(i)
        self.parents: dict[str, set] = defaultdict(set)   # object id -> the ids it references (one hop)
        for c, P, p in self.links:
            for o, ix in self.recs[c].items():
                for i in ix[:3]:
                    v = self.flats[i].get(p)
                    if isinstance(v, str) and self.of.get(v) == P:
                        self.parents[o].add(self.canon[v])

    def describe(self) -> dict:
        return {"families": len(self.members), "split": dict(self.split),
                "objects": {fm: {"id": self.idpath[fm], "n": len(o)} for fm, o in self.recs.items()},
                "links": [{"child": c, "parent": P, "via": p} for c, P, p in self.links]}


def _counter(c) -> bool:
    """Values that are whole numbers written as text (a resource version, a sequence number): they number a feed's
    records, each its own, whatever the records are about; never an occurrence's own id."""
    return sum(1 for v in c if v.isdigit()) >= 0.95 * len(c)


def _idlike(c) -> float:
    """The share of values shaped like generated ids: long tokens mixing letters and digits, no spaces."""
    n = 0
    for v in c:
        if len(v) >= 12 and " " not in v and sum(ch.isdigit() for ch in v) >= 0.15 * len(v) and \
                any(ch.isalpha() for ch in v):
            n += 1
    return n / max(1, len(c))


def _num(v):
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return float(v)


def _median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


# ------------------------------------------------------------------------------------------------- convergence

def _end_values(ix: Index, objs: dict[str, list[int]]) -> list[tuple[str, str]]:
    """Values of a low-cardinality text leaf that mark an object's last record: >= 90% of their records are an
    object's last, and they end >= 20% of the objects that have more than one record (a snapshot's DELETED)."""
    occ, last = Counter(), Counter()
    multi = 0
    for o, r in objs.items():
        if len(r) > 1:
            multi += 1
        for k, i in enumerate(r):
            for q, v in ix.flats[i].items():
                if isinstance(v, str) and len(v) <= 20:
                    occ[(q, v)] += 1
                    if k == len(r) - 1 and len(r) > 1:
                        last[(q, v)] += 1
    per = Counter(q for q, _v in occ)
    return [(q, v) for (q, v), n in occ.items() if per[q] <= 10 and n >= 3 and last[(q, v)] >= 0.9 * n
            and last[(q, v)] >= 0.2 * max(1, multi)]


def _live(kids, t):
    return sum(1 for a, b in kids if a <= t < b)


def _reach(kids, tm, v, within=WITHIN, strict=False):
    """The first time at or after ``tm`` (within ``within``) when the number of live children equals ``v``."""
    pts = sorted({tm} | {a for a, b in kids if tm <= a <= tm + within} | {b for a, b in kids if tm <= b <= tm + within})
    if strict:
        pts = [t for t in pts if t < tm + within]
    for t in pts:
        if _live(kids, t) == v:
            return t
    return None


def _steps(ix: Index, c: str, kid_spans: dict) -> tuple[dict, dict]:
    """Each parent's live children as steps ``{parent: [(time, +1 | -1)]}``, and the same for the children in each
    state ``{(path, value): {parent: [...]}}``: a state is a text or flag value of a path that changes within the life of
    ``STATES_VARY`` of the children or more and has at most ``STATES_MOST`` values (a pod's ready flag, its phase)."""
    recs = ix.recs[c]
    vals: dict = defaultdict(set)
    varies = Counter()
    for o, r in recs.items():
        seen = defaultdict(set)
        for i in r:
            for q, v in ix.flats[i].items():
                if isinstance(v, bool) or (isinstance(v, str) and len(v) <= 60 and not ISO.match(v)):
                    seen[q].add(v)
        for q, vs in seen.items():
            vals[q] |= vs
            varies[q] += len(vs) > 1
    paths = [q for q, n in varies.items() if n >= STATES_VARY * len(recs) and 2 <= len(vals[q]) <= STATES_MOST]
    live: dict = defaultdict(list)
    state: dict = defaultdict(lambda: defaultdict(list))
    for o, (par, a, b, r) in kid_spans.items():
        live[par].append((a, 1))
        if b < math.inf:
            live[par].append((b, -1))
        for q in paths:
            was = None
            for i in r:
                t = ix.times[i]
                if t >= b:
                    break
                v = ix.flats[i].get(q)
                if v != was:
                    if was is not None:
                        state[(q, was)][par].append((t, -1))
                    if v is not None:
                        state[(q, v)][par].append((t, 1))
                    was = v
            if was is not None and b < math.inf:
                state[(q, was)][par].append((b, -1))
    return live, state


def _error(steps: dict, held: dict, T1: float) -> float | None:
    """The time-weighted mean of |count - value| over each parent's held spans (``held``: ``{parent: [(from, value,
    until)]}``, in time order): how far the count sits from the field."""
    tot = err = 0.0
    for par, xs in held.items():
        st = sorted(steps.get(par, ()))
        k = n = 0
        for tm, v, t1 in xs:
            while k < len(st) and st[k][0] <= tm:
                n += st[k][1]
                k += 1
            t = tm
            while k < len(st) and st[k][0] < t1:
                err += (st[k][0] - t) * abs(n - v)
                tot += st[k][0] - t
                t = st[k][0]
                n += st[k][1]
                k += 1
            err += (t1 - t) * abs(n - v)
            tot += t1 - t
    return err / tot if tot > 0 else None


def _setpoint(ix: Index, c: str, spans: dict, found: list[dict], fields: dict) -> dict | None:
    """Of the fields the children reach (``found``), the setpoint: never a field that sits at the count of the children
    in one state (``COUNTED``: it reads them, said as ``counted``); of the rest, the one the live children sit nearest
    on the most parents (``holds``), then the one no other leads (``led``), the most changes. None when every field
    reads a state."""
    # how far the live children sit from each field between its changes (each held to its next), parent by parent,
    # and over all parents from the children in each state
    live, state = _steps(ix, c, spans)
    apart = {}
    per: dict = {}
    for y in found:
        ts = defaultdict(list)
        for par, tm, v in fields[y["field"]]:
            ts[par].append((tm, v))
        held = {par: [(tm, v, (xs[j + 1][0] if j + 1 < len(xs) else ix.T1)) for j, (tm, v) in enumerate(xs)]
                for par, xs in ts.items()}
        per[y["field"]] = {par: _error(live, {par: h}, ix.T1) for par, h in held.items()}
        e = _error(live, held, ix.T1)
        y["error"] = round(e, 3) if e is not None else None
        if not e:
            continue
        es = [(x, k) for k, by in state.items() if (x := _error(by, held, ix.T1)) is not None]
        if es:
            x, k = min(es, key=lambda z: (z[0], repr(z[1])))
            if x <= COUNTED * e:                 # (it reads the children in that state: what was seen)
                apart[y["field"]] = {"state": f"{k[0]} = {k[1]}", "error": round(x, 3), "live_error": round(e, 3)}
    kept = [y for y in found if y["field"] not in apart]
    if not kept:
        return None

    def beats(f, g):
        """Parent by parent, the live children sit nearer f than g on more parents than the other way round (a
        vote, so that one parent held far off, saturated, decides nothing)."""
        pf, pg = per[f], per[g]
        d = [pf[q] - pg[q] for q in pf.keys() & pg.keys() if pf[q] is not None and pg[q] is not None]
        return sum(x < 0 for x in d) > sum(x > 0 for x in d)
    for y in kept:
        y["holds"] = sum(beats(y["field"], z["field"]) for z in kept) - \
            sum(beats(z["field"], y["field"]) for z in kept)
    best = min(kept, key=lambda y: (-y["holds"], y["led"], -y["changes"], -(y["share"] - y["null"]), y["lag_s"],
                                    y["field"]))
    best["class"] = sorted(y["field"] for y in kept if y["changes"] == best["changes"] and
                           y["share"] == best["share"] and per[y["field"]] == per[best["field"]])
    if apart:
        best["counted"] = apart
    return best


def convergence(ix: Index, seed: int = 7) -> list[dict]:
    out = []
    for c, P, path in ix.links:
        kids_of = defaultdict(list)
        spans = {}
        endv = _end_values(ix, ix.recs[c])
        for o, r in ix.recs[c].items():
            par = ix.canon.get(Counter(ix.flats[i].get(path) for i in r).most_common(1)[0][0])
            if endv:
                end = next((ix.times[i] for i in r if any(ix.flats[i].get(q) == v for q, v in endv)), math.inf)
            else:
                end = ix.times[r[-1]] if ix.times[r[-1]] < ix.T1 - 60 else math.inf
            kids_of[par].append((ix.times[r[0]], end))
            spans[o] = (par, ix.times[r[0]], end, r)
        parents = [x for x in ix.recs[P] if x in kids_of]
        if len(parents) < 2:                           # (no other parent's children: no null to beat)
            continue
        rng = random.Random(seed)
        fields = defaultdict(list)                     # path -> [(parent, time, value)]
        for par in parents:
            prev: dict = {}
            for i in ix.recs[P][par]:
                for p, v in ix.flats[i].items():
                    x = _num(v)
                    if x is None or x < 0 or x > 1000 or x != int(x):
                        continue
                    if prev.get(p) != x:
                        fields[p].append((par, ix.times[i], x))
                        prev[p] = x
        found = []
        for p, chs in fields.items():
            chs = [x for x in chs if x[1] <= ix.T1 - WITHIN]
            n = len(chs)
            if n < CHANGES_MIN:
                continue
            reached = nulls = before = 0
            lags, hits = [], []
            for par, tm, v in chs:
                kids = kids_of.get(par, ())
                # (the null: another parent's children, never this one's: drawing this parent counted as a miss,
                # which lowered the null by a share of 1/parents, half of it with two parents)
                other = rng.choice([x for x in parents if x != par])
                before += _live(kids, tm - 1.0) == v           # (already there as it changed: a reading)
                h = _reach(kids, tm, v)
                if h is not None:
                    reached += 1
                    lags.append(h - tm)
                    hits.append((par, tm, v, h))
                if _reach(kids_of.get(other, ()), tm, v) is not None:
                    nulls += 1
            share, null = reached / n, nulls / n
            if share - null >= OVER_NULL and share >= SHARE_MIN and before / n <= LEADS:
                movers = [x for x in lags if x > 0]
                found.append({"field": p, "share": round(share, 3), "null": round(null, 3), "changes": n,
                              "before": round(before / n, 3), "lag_s": round(_median(movers) or 0.0, 1),
                              "_chs": chs, "_hits": hits})
        if not found:
            continue
        # which leads: for each pair of fields, how often one takes a value the other took shortly before (same
        # parent), each way. A reading of the result takes the setpoint's values after it (a ready count coming back
        # to the desired one); the setpoint is the field no other leads, of those the one with the most changes.
        # (Fields changing in the same record are one class and lead neither way.)
        took = {}
        for y in found:
            d = defaultdict(list)
            for par, tm, v in fields[y["field"]]:
                d[(par, v)].append(tm)
            took[y["field"]] = d

        def after(y, g):
            return sum(1 for par, tm, v in fields[y] if any(tm - WITHIN <= t < tm - 1e-6 for t in took[g].get((par, v), ())))
        names = [y["field"] for y in found]
        led = Counter()
        for i, y in enumerate(names):
            for g in names[i + 1:]:
                yg, gy = after(y, g), after(g, y)
                if yg > 1.5 * gy and yg >= 3:
                    led[y] += 1
                elif gy > 1.5 * yg and gy >= 3:
                    led[g] += 1
        for y in found:
            y["led"] = led[y["field"]]
        best = _setpoint(ix, c, spans, found, fields)
        if best is None:                             # (every field reads a state of the children: no setpoint)
            continue
        out.append({"shape": "convergence", "child": c, "parent": P, "via": path, **best})
    # a parent record written after the act (lag 0) is not when it was decided: the lag is read from the same value's
    # earlier change in another parent of the same children's chain (an ancestor: a Deployment's before its RS's)
    for x in out:
        if x["lag_s"] > 0:
            continue
        lags = []
        for y in out:
            if y is x or y["lag_s"] <= 0:
                continue
            by_v = defaultdict(list)
            for _par, tm, v in y["_chs"]:
                by_v[v].append(tm)
            for _par, tm, v, h in x["_hits"]:
                prior = [t for t in by_v.get(v, ()) if tm - WITHIN <= t <= tm]
                if prior:
                    lags.append(h - max(prior))
        if lags:
            x["lag_s"] = round(_median(lags), 1)
            x["lag_from"] = "an ancestor's change of the same value"
    one: dict = {}                                     # one per (child, parent), whatever path names the parent
    for x in out:
        k = (x["child"], x["parent"])
        if k not in one or (x["share"] - x["null"], -x["lag_s"]) > (one[k]["share"] - one[k]["null"], -one[k]["lag_s"]):
            one[k] = x
    out = list(one.values())
    for x in out:
        x.pop("_chs", None)
        x.pop("_hits", None)
        x["sign"] = -1                                 # children made while below the field, removed while above
        x["says"] = (f"live {x['child']} per {x['parent']} reach its {x['field']} after {x['share']:.0%} of "
                     f"{x['changes']} changes (another parent's: {x['null']:.0%}), median {x['lag_s']:g} s" +
                     "".join(f"; its {f} reads the {x['child']} with {a['state']}, never what it holds them at"
                             for f, a in sorted((x.get("counted") or {}).items())))
    return out


# ------------------------------------------------------------------------------------------------ per-object laws

def _end_marks(ix: Index, objs: dict[str, list[int]]) -> list[tuple[str, str]]:
    """``_end_values`` over each object's own records in every family: a value, or a family (``("@family", F)``),
    that is an object's last record (a departure recorded as its own event, not a status)."""
    occ, last = Counter(), Counter()
    multi = 0
    for o, r in objs.items():
        if len(r) > 1:
            multi += 1
        for k, i in enumerate(r):
            keys = {("@family", ix.fam[i])} | {(q, v) for q, v in ix.flats[i].items() if isinstance(v, str)
                                               and len(v) <= 20}
            for kv in keys:
                occ[kv] += 1
                if k == len(r) - 1 and len(r) > 1:
                    last[kv] += 1
    per = Counter(q for q, _v in occ)
    return [(q, v) for (q, v), n in occ.items() if (q == "@family" or per[q] <= 10) and n >= 3
            and last[(q, v)] >= 0.9 * n and last[(q, v)] >= 0.2 * max(1, multi)]


def _marked(ix: Index, i: int, marks) -> bool:
    return any((ix.fam[i] == v) if q == "@family" else (ix.flats[i].get(q) == v) for q, v in marks)


def lives(ix: Index, c: str) -> tuple[dict[str, tuple[float, float, dict]], list]:
    """Each object of family ``c``: (born, ended, its first record's numbers), born at its first own record, ended at
    its record of an end mark (``_end_marks``) or never; and the marks."""
    objs = {o: sorted(set(ix.own.get(o) or ()) | set(r)) for o, r in ix.recs[c].items()}
    marks = _end_marks(ix, objs)
    out = {}
    for o, r in objs.items():
        end = next((ix.times[i] for i in r if _marked(ix, i, marks)), math.inf)
        first = ix.recs[c][o][0]
        out[o] = (ix.times[r[0]], end, {p: x for p, v in ix.flats[first].items() if (x := _num(v)) is not None})
    return out, marks


def object_rows(ix: Index, P: str) -> tuple[dict[str, list[tuple[float, dict]]], dict]:
    """Each object of family ``P`` as rows, one a record of it: its own numbers (``own:PATH``) and, for each family of
    objects that name it (a reference: ``ix.links``), its live ones (``live:C``), those made since its previous record
    (``made:C``) and their numbers summed (``made:C:PATH``). ``{object: [(time, columns)]}`` and what each derived
    column is (``{column: (C, path, marks)}``)."""
    kids: dict = {}
    for c, P2, via in ix.links:
        if P2 != P or c == P:
            continue
        lv, marks = lives(ix, c)
        by = defaultdict(list)
        for o, (a, b, nums) in lv.items():
            par = ix.canon.get(Counter(ix.flats[i].get(via) for i in ix.recs[c][o]).most_common(1)[0][0])
            if par is not None:
                by[par].append((a, b, nums))
        kids[c] = (by, marks, via)
    derived = {}
    out = {}
    for o, r in ix.recs[P].items():
        rows, prev_t = [], None
        for i in r:
            t = ix.times[i]
            cols = {f"own:{p}": x for p, v in ix.flats[i].items() if (x := _num(v)) is not None}
            for c, (by, marks, via) in kids.items():
                ks = by.get(o, ())
                cols[f"live:{c}"] = float(sum(1 for a, b, _n in ks if a <= t < b))
                derived[f"live:{c}"] = (c, None, marks, via)
                if prev_t is not None:
                    new = [n for a, _b, n in ks if prev_t < a <= t]
                    cols[f"made:{c}"] = float(len(new))
                    derived[f"made:{c}"] = (c, None, marks, via)
                    for q in {q for _a, _b, n in ks for q in n}:
                        cols[f"made:{c}:{q}"] = float(sum(n.get(q, 0.0) for n in new))
                        derived[f"made:{c}:{q}"] = (c, q, marks, via)
            rows.append((t, cols))
            prev_t = t
        out[o] = rows
    return out, derived


def _granger(rows_of_obj: dict, s: str, d: str, kind: str, want: int, shifts: int, seed: str) -> dict:
    """Does the decision move what it reads? The sensor's change over the next ``h`` records (h on a doubling grid)
    regressed on its level and its last change (each object's own mean taken out) and what the decision just did (a
    level's move over the last ``h`` records; an amount, summed over them): the decision's coefficient, as a t, signed so that
    a balancing effect (``want``: the opposite of the law's sign) is positive; the largest over ``h``. Its null: the
    decision rotated within each object (its timing broken, its values kept), the same largest taken. A reading
    computed from the sensor (a follower) carries nothing the sensor's own past does not, and a decision its sensor
    never answers moves nothing: neither beats its rotations."""
    objs = []
    for o, rows in rows_of_obj.items():
        xs = [c.get(s) for _t, c in rows]
        us = [c.get(d) for _t, c in rows]
        if sum(1 for v in xs if v is not None) < 8:
            continue
        objs.append((xs, us))
    if not objs:
        return {"t": None, "p": None}

    def stat(series) -> float:
        best = -math.inf
        for h in (1, 2, 4, 8):
            X, Y = [], []
            for xs, us in series:
                okx = [v for v in xs if v is not None]
                oku = [v for v in us if v is not None]
                if not okx or not oku:
                    continue
                mx, mu = sum(okx) / len(okx), sum(oku) / len(oku)
                for i in range(1, len(xs) - h):
                    x0, x1, xm = xs[i], xs[i + h], xs[i - 1]
                    if x0 is None or x1 is None or xm is None:
                        continue
                    if kind == "amount":
                        win = [v for v in us[max(0, i - h + 1):i + 1] if v is not None]
                        if not win:
                            continue
                        uu = sum(win)
                    else:
                        j = max(0, i - h)
                        if us[i] is None or us[j] is None:
                            continue
                        uu = us[i] - us[j]                 # (what it just did: its move, not its level, which its
                        #                                    law ties to the reading it acts on)
                    X.append([1.0, x0 - mx, x0 - xm, uu])
                    Y.append(x1 - x0)
            if len(Y) < 16 or len({r[3] for r in X}) < 2:
                continue
            w = stats.fit(X, Y, 1e-9)
            res = [y - stats.predict(w, r) for r, y in zip(X, Y)]
            s2 = sum(e * e for e in res) / max(1, len(Y) - 4)
            # (the coefficient's variance from the decision's spread left after the other regressors, approximately)
            ux = [r[3] for r in X]
            fu = stats.fit([r[:3] for r in X], ux, 1e-9)
            ru = [u - stats.predict(fu, r[:3]) for r, u in zip(X, ux)]
            suu = sum(e * e for e in ru)
            if suu <= 1e-12 or s2 <= 0:
                continue
            best = max(best, want * w[3] / math.sqrt(s2 / suu))
        return best
    real = stat(objs)
    if real == -math.inf:
        return {"t": None, "p": None}
    rng = random.Random(seed)
    null = []
    for _k in range(shifts):
        rot = []
        for xs, us in objs:
            k = rng.randint(max(1, len(us) // 5), max(1, 4 * len(us) // 5))
            rot.append((xs, us[-k:] + us[:-k]))
        null.append(stat(rot))
    p = (1 + sum(1 for v in null if v >= real)) / (1 + len(null))
    low = (1 + sum(1 for v in null if v <= real)) / (1 + len(null))
    fin = sorted(v for v in null if v > -math.inf)
    return {"t": round(real, 2), "p": round(p, 4), "p_low": round(low, 4),
            "null_median": round(fin[len(fin) // 2], 2) if fin else None}


def object_laws(ix: Index) -> list[dict]:
    """Per-object laws: in each family of objects, a number that moves within an object (its own, or how many objects
    naming it live or are made) as a controller's decision, scored by ``hazard`` on rows one a record of each object
    (``obj`` the object: its previous decision and reading are its own, and the sensor's shift null rotates within each
    object) against every other number of its record read now or a record before. Kept when its best law beats
    persistence, its momentum, every copy and the shifted sensor (``hazard.evaluate``: ``p``), and the decision moves
    what it reads back (``_granger``: ``closure_p``): a law alone is a relation, a loop also closes. The law's forms
    are the hazard's (a line, a line on the error from a field, a velocity PI, the ratio an HPA uses ...), not one
    system's."""
    from . import hazard as hz
    from .loops import HZ_LAGS, HZ_MOST, HZ_P_SHIFTS
    from .claims import Q
    out = []
    for P, objs in ix.recs.items():
        if len(objs) < 2 or sum(len(r) for r in objs.values()) < 4 * hz.SHIFTS:
            continue
        rows, derived = object_rows(ix, P)
        # the newest rows at most (the hazard's cost is in its rows), every object's
        allr = sorted((t, o) for o, rs in rows.items() for t, _c in rs)
        since = allr[-HZ_MOST][0] if len(allr) > HZ_MOST else -math.inf
        rows = {o: [(t, c) for t, c in rs if t >= since] for o, rs in rows.items()}
        cols = Counter(k for rs in rows.values() for _t, c in rs for k in c)
        n = sum(len(rs) for rs in rows.values())
        present = [k for k, m in cols.items() if m >= PRESENT * n or k.startswith(("live:", "made:"))]
        own = [k for k in present if k.startswith("own:")]
        if len(own) > FIELDS_MOST:                     # (a record of many numbers is a reading, not a decision's)
            continue

        def moves(k):
            m, vals = 0, set()
            for rs in rows.values():
                prev = None
                for _t, c in rs:
                    v = c.get(k)
                    if v is not None:
                        vals.add(v)
                        m += prev is not None and v != prev
                        prev = v
            return m, len(vals)
        share = {}                                     # (how often each number moves, of the rows it is in)
        decs = []
        for k in present:
            m, nv = moves(k) if not k.startswith("made:") else (sum(1 for rs in rows.values() for _t, c in rs
                                                                    if c.get(k)), 2)
            share[k] = m / max(1, cols[k])
            if m >= 2 * LEAST and nv >= 2:           # (the hazard's own minimum: moves to fit on each half)
                decs.append(k)
        for D in decs:
            kind = "amount" if D.startswith("made:") else "level"
            child = derived.get(D, (None,))[0]
            sens = [k for k in own if k != D and not (D.startswith(("live:", "made:")) and k.startswith(("live:", "made:")))]
            sens += [k for k in present if k.startswith("live:") and k != D and not D.startswith(("live:", "made:"))]
            other = [k for k in own if k != D]
            # (a controller holds its output between its passes and inside its deadband while what it reads moves
            # with the world: a number moving at least half as often as a reading follows the world with it (a count
            # of arrivals, a reading computed from it, the plant's response to the true decision), never decides it)
            sens = [S for S in sens if share[D] <= HOLDS * share.get(S, 0.0)]
            cands = []
            for S in sens:
                for when in ("previous", "this"):
                    obj, t, u, x, up, xp = [], [], [], [], [], []
                    fields = defaultdict(list)
                    for o, rs in rows.items():
                        for j, (tt, c) in enumerate(rs):
                            pc = rs[j - 1][1] if j else {}
                            obj.append(o)
                            t.append(tt)
                            u.append(c.get(D))
                            x.append((pc if when == "previous" else c).get(S))
                            for f in other:
                                fields["this:" + f].append(c.get(f))
                                fields["previous:" + f].append(pc.get(f) if j else None)
                    r = hz.rows_of(obj, t, u, x, kind, fields=dict(fields))
                    if len(r["u"]) < 2 * LEAST:
                        continue
                    al = hz.aliases(r)
                    if f"this:{S}" in al or (when == "previous" and f"previous:{S}" in al):
                        continue                         # (the decision itself, written twice: never its reading)
                    cands.append((_screen(r), S, when, r))
            cands.sort(key=lambda z: -z[0])
            best = None
            for _sc, S, when, r in cands[:HZ_LAGS]:
                ev = hz.evaluate(r, shifts=0)
                if not ev.get("law") or ev["gain"] <= 0 or not ev["beats"]["copies"] or ev["copy_of"]:
                    continue
                if best is None or ev["gain"] > best[0]:
                    best = (ev["gain"], S, when, r, ev)
            if best is None:
                continue
            g, S, when, r, ev = best
            full = hz.evaluate(r, shifts=HZ_P_SHIFTS)
            if not full.get("ok") or (full.get("p") or 1.0) > Q:
                continue
            law = full["law"]
            sign = law.get("sign") or 1
            cl = _granger(rows, S, D, kind, -sign, HZ_P_SHIFTS, f"{P}:{D}:{S}")
            closed = cl["p"] is not None and cl["p"] <= Q and cl["t"] >= Z_Q
            if cl["t"] is not None and cl["t"] <= -Z_Q and cl["p_low"] <= Q:
                continue                              # (refuted: its moves go with its reading moving further away,
                #                                       as a reading that follows a trending level does, further than
                #                                       its own moves at other times do)
            per = _median([b - a for rs in rows.values() for (a, _x), (b, _y) in zip(rs, rs[1:])]) or 60.0
            fld = law["law"].get("field") if isinstance(law.get("law"), dict) else None
            spf = fld.split(":", 1)[1] if fld else None
            dv = derived.get(D) or (None, None, (), None)
            out.append({"shape": "law", "family": P, "decision": D, "kind": kind, "child": child,
                        "via": dv[3], "marks": [list(m) for m in dv[2]] if child else [],
                        "ends": sorted({m[1] for m in dv[2] if m[0] == "@family"}) if child else [],
                        "reading": S, "reading_from": when, "form": law["form"], "sign": sign,
                        "setpoint": None if law.get("sp") is None else round(float(law["sp"]), 4),
                        "setpoint_field": spf[4:] if spf and spf.startswith("own:") else None,
                        "bits": round(full["gain"], 1), "p": full.get("p"), "eps": round(law["eps"], 3),
                        "closure_t": cl["t"], "closure_p": cl["p"], "closed": closed, "n": full.get("n"),
                        "moves": round(share[D], 3), "reading_moves": round(share[S], 3),
                        "lag_s": round(per if when == "previous" else per / 2, 1), "every_s": round(per, 1),
                        "says": f"{_col_words(D)} follows {when} {_col_words(S)} per {kind_of_family(P)} "
                                f"({law['form']}, {full['gain']:.0f} bits held out over persistence and every copy, "
                                f"shifted p {full.get('p')}); " + (f"it moves its reading back (closure t {cl['t']}, p {cl['p']})"
                                                     if closed else "that it moves its reading back is untested "
                                                     f"(closure t {cl['t']}, p {cl['p']})")})
    # one loop per thing acted on: a family's own number, or each family of objects naming it (its live ones, those
    # made, their numbers summed: one decision seen three ways), the most bits held out; and a number of the family's
    # own that moves in the same records as the objects a kept loop makes (an "on order" beside the orders opened) is
    # that act recorded again, not a second controller
    acts = {(x["family"], x["decision"]) for x in out if x["child"]}
    out = [x for x in out if x["child"] or not any(
        _together_moves(ix, x["family"], x["decision"], d) >= PRESENT for f, d in acts if f == x["family"])]
    # two numbers of a family written alike (equal on nearly every record: a desired count and the current one beside
    # it) are one decision, said once: the one the other copies a record later is kept
    keep = []
    for x in out:
        twin = next((y for y in keep if y["family"] == x["family"] and not x["child"] and not y["child"]
                     and _alike(ix, x["family"], x["decision"], y["decision"])), None)
        if twin is None:
            keep.append(x)
        elif _lags(ix, x["family"], twin["decision"], x["decision"]):
            keep[keep.index(twin)] = x
    out = keep
    best: dict = {}
    for x in out:
        k = (x["family"], x["child"] or x["decision"])
        if k not in best or (x["closed"], x["bits"]) > (best[k]["closed"], best[k]["bits"]):
            best[k] = x
    return sorted(best.values(), key=lambda x: (x["family"], x["decision"]))


def _alike(ix: Index, P: str, a: str, b: str) -> bool:
    rows, _d = object_rows(ix, P)
    pairs = [(c.get(a), c.get(b)) for rs in rows.values() for _t, c in rs if c.get(a) is not None]
    return bool(pairs) and sum(1 for u, v in pairs if u == v) >= ALIKE * len(pairs)


def _lags(ix: Index, P: str, a: str, b: str) -> bool:
    """``a`` takes ``b``'s previous value more often than ``b`` takes ``a``'s (``a`` copies ``b`` a record later)."""
    rows, _d = object_rows(ix, P)
    ab = ba = 0
    for rs in rows.values():
        for (_t0, c0), (_t1, c1) in zip(rs, rs[1:]):
            if c1.get(a) != c0.get(a) and c1.get(a) == c0.get(b):
                ab += 1
            if c1.get(b) != c0.get(b) and c1.get(b) == c0.get(a):
                ba += 1
    return ab > ba


def _together_moves(ix: Index, P: str, a: str, b: str) -> float:
    """The share of column ``a``'s rises (or of its falls, the larger) in rows where ``b`` moves too (object by
    object): a number one act writes rises (or falls) exactly when the act happens, whatever else moves it back."""
    rows, _d = object_rows(ix, P)
    n, both = Counter(), Counter()
    for rs in rows.values():
        pa = pb = None
        for _t, c in rs:
            va, vb = c.get(a), c.get(b)
            mb = vb is not None and (vb != 0 if b.startswith("made:") else (pb is not None and vb != pb))
            if va is not None and pa is not None and va != pa:
                d = va > pa
                n[d] += 1
                both[d] += mb
            pa, pb = va, vb
    return max((both[d] / n[d] for d in n if n[d] >= LEAST), default=0.0)


def _screen(r: dict) -> float:
    x, u = r["x"], r["u"]
    out = abs(stats.corr(x, u)) if len(set(u)) > 1 else 0.0
    if r["kind"] == "level":
        ii = [i for i in range(len(u)) if r["up"][i] is not None]
        dv = [u[i] - r["up"][i] for i in ii]
        if len(set(dv)) > 1:
            out = max(out, abs(stats.corr([x[i] for i in ii], dv)))
    return out if out == out else 0.0


def _col_words(k: str) -> str:
    kind, _, rest = k.partition(":")
    if kind == "own":
        return rest.removeprefix("data.")
    if kind == "live":
        return f"live {kind_of_family(rest)}"
    c, _, q = rest.partition(":")
    return f"{kind_of_family(c)} made" + (f" ({q.removeprefix('data.')} summed)" if q else "")


def kind_of_family(fam: str) -> str:
    m = re.match(r"^[^/]*/([^{]*)(?:\{(.*)\})?$", fam)
    return (m.group(2) or m.group(1).split(".")[-1]) if m else fam


# ---------------------------------------------------------------------------------------------------- reactions

def _atoms(ix: Index) -> dict[tuple, list[int]]:
    """Categorical values (family, path, value): text with at most CATEGORIES_MOST values per (family, path), and
    flags (numbers with at most 3 values), on paths that vary within the family; each to the events holding it."""
    vals = defaultdict(Counter)
    for i, f in enumerate(ix.flats):
        fm = ix.fam[i]
        for p, v in f.items():
            if isinstance(v, bool):
                v = str(v)
            if isinstance(v, str) and len(v) <= 60 and not ISO.match(v) and v.count(" ") < 3:
                vals[(fm, p)][v] += 1
            elif _num(v) is not None:
                vals[(fm, p)][v] += 1
    # a path whose value changes within an object's life (a state, a reason, a flag), never an attribute each object
    # keeps, nor an object's id
    varies = Counter()
    multi = Counter()
    for fm, objs in ix.recs.items():
        for o, r in objs.items():
            if len(r) < 2:
                continue
            seen = defaultdict(set)
            for i in r:
                for p, v in ix.flats[i].items():
                    if not isinstance(v, dict | list):
                        seen[p].add(v if not isinstance(v, float) else round(v, 6))
            for p, vs in seen.items():
                multi[(fm, p)] += 1
                varies[(fm, p)] += len(vs) > 1
    keep = {}
    # a path that holds a family's object ids (of five objects or more) holds ids wherever it appears, never a
    # category: a worker's id on a job's record is the worker, even when that worker's own records came before the
    # record read
    idpaths = {q for f2, q in ix.idpath.items() if len(ix.recs.get(f2, ())) >= 5}
    for (fm, p), c in vals.items():
        if not 2 <= len(c) <= CATEGORIES_MOST or p == ix.idpath.get(fm) or p in idpaths:
            continue
        nums = all(_num(v) is not None for v in c)
        if nums and len(c) > 3:
            continue
        if fm in ix.recs and multi[(fm, p)] >= 3 and varies[(fm, p)] < 0.2 * multi[(fm, p)]:
            continue
        ok = {v for v, n in c.items() if n >= 2 and not (isinstance(v, str) and v in ix.of and
                                                         len(ix.recs.get(ix.of[v], ())) >= 5)}
        if ok:
            keep[(fm, p)] = ok
    out = defaultdict(list)
    for i, f in enumerate(ix.flats):
        fm = ix.fam[i]
        for p, v in f.items():
            if isinstance(v, bool):
                v = str(v)
            k = keep.get((fm, p))
            if k and v in k:
                out[(fm, p, v)].append(i)
    # a flag within a named series: a number with many values over the family but at most 3 within one value of a
    # name (a metric stream's StatusCheckFailed reading 0 or 1 among its CPU percentages): "name = v, number = x"
    best_name: dict = {}                                # (one name a family: the one with the most values)
    for (fm, p), c in vals.items():
        if 2 <= len(c) <= CATEGORIES_MOST and all(isinstance(v, str) and " " not in v for v in c) and \
                _idlike(c) < 0.5 and not any(ix.of.get(v) == fm for v in c) and \
                len(c) > best_name.get(fm, (0, None))[0]:
            best_name[fm] = (len(c), p)
    for fm, (_n, p) in best_name.items():
        per = defaultdict(lambda: defaultdict(Counter))
        for i in ix.members[fm]:
            f = ix.flats[i]
            nv = f.get(p)
            if not isinstance(nv, str):
                continue
            for q, x in f.items():
                if _num(x) is not None and (fm, q) in vals and len(vals[(fm, q)]) > 3:
                    per[nv][q][x] += 1
        for nv, qs in per.items():
            for q, c in qs.items():
                if 2 <= len(c) <= 3 and min(c.values()) >= 2 and sum(c.values()) >= SERIES_MIN:
                    rare = min(c, key=lambda x: c[x])           # (the flag raised: the rarer of its values)
                    out[(fm, f"{p}={nv}:{q}", rare)] = [i for i in ix.members[fm] if ix.flats[i].get(p) == nv and
                                                        ix.flats[i].get(q) == rare]
    return out


def _ids(ix: Index) -> tuple[list[frozenset], list[frozenset]]:
    """Each event's object (the one its family's records are about, as an id; else every object it names), and that
    with the objects it references (one hop: a pod's node and ReplicaSet)."""
    own, up = [], []
    for i, f in enumerate(ix.flats):
        p = ix.about.get(ix.fam[i])
        v = f.get(p) if p else None
        if isinstance(v, str) and v in ix.of:
            s = {ix.canon[v]}
        else:
            s = {ix.canon[x] for x in f.values() if isinstance(x, str) and x in ix.of}
        u = set(s)
        for o in s:
            u |= ix.parents.get(o, set())
        own.append(frozenset(s))
        up.append(frozenset(u))
    return own, up


def reactions(ix: Index, seed: int = 11) -> list[dict]:
    atoms = _atoms(ix)
    ids, ups = _ids(ix)
    span = ix.T1 - ix.T0
    if span <= 2 * WINDOW / 4:
        return []
    # how many objects of each family the record names
    objs_of = Counter(ix.of.values())
    # B's occurrences by object: (atom) -> {id: sorted times}
    occ = {}
    for a, evs in atoms.items():
        d = defaultdict(list)
        for i in evs:
            for o in ups[i]:
                d[o].append(ix.times[i])
        if d:
            occ[a] = d
    by_obj = defaultdict(list)                         # id -> [(time, atom)], sorted
    for a, d in occ.items():
        for o, ts in d.items():
            by_obj[o].extend((t, a) for t in ts)
    by_obj = {o: ([t for t, _a in v], [a for _t, a in v])
              for o, v in ((o, sorted(v, key=lambda x: x[0])) for o, v in by_obj.items())}
    # triggers: rare on the objects they name
    trig = []
    cover: dict = {}
    for a, evs in atoms.items():
        if len(evs) < TRIGGER_MIN or a not in occ:
            continue
        mine = {o for i in evs for o in ids[i]}
        named = Counter(ix.of[o] for o in mine)
        fams = [fm for fm, n in named.items() if objs_of[fm] >= 5]
        if not fams:
            continue
        cov = max(len({o for o in mine if ix.of[o] == fm}) / objs_of[fm] for fm in fams)
        if cov > RARE:
            continue
        cover[a] = round(cov, 3)
        trig.append((len(evs), a))
    trig.sort(key=lambda x: (x[0], repr(x[1])), reverse=True)
    trig = [a for _n, a in trig[:ATOMS_MOST]]
    found = []
    for a in trig:
        evs = atoms[a]
        pts = [(ix.times[i], ids[i], i) for i in evs]
        # candidate reactions: atoms of other events naming the same objects within the window
        cands = Counter()
        for t, s, i0 in pts:
            seen = set()
            for o in s:
                xs = by_obj.get(o)
                if not xs:
                    continue
                tt, aa = xs
                j = bisect_right(tt, t + LAG_MIN)
                while j < len(tt) and tt[j] <= t + WINDOW:
                    b = aa[j]
                    if b != a and not (b[0] == a[0] and ":" in b[1] and b[1].split(":")[0] == a[1].split(":")[0]):
                        seen.add(b)
                    j += 1
            for b in seen:
                cands[b] += 1
        for b, n in sorted(cands.items(), key=lambda x: repr(x[0])):
            if n < SHARE_REACT * len(pts):
                continue
            d = occ[b]

            def hits(times, w=WINDOW):
                h, lags = 0, []
                for t, (_t0, s, _i) in zip(times, pts):
                    first = None
                    for o in s:
                        ts = d.get(o)
                        if not ts:
                            continue
                        j = bisect_right(ts, t + LAG_MIN)
                        if j < len(ts) and ts[j] <= t + w:
                            first = ts[j] if first is None else min(first, ts[j])
                    if first is not None:
                        h += 1
                        lags.append(first - t)
                return h, lags
            h, lags = hits([t for t, _s, _i in pts])
            if h < SHARE_REACT * len(pts):
                continue
            # the window the reaction lands in: a few times its median lag (the same window for the shifted triggers)
            w = min(WINDOW, max(SPREAD_MIN, SPREAD * _median(lags)))
            h, lags = hits([t for t, _s, _i in pts], w)
            share = h / len(pts)
            if share < SHARE_REACT:
                continue
            # (each pair's shifts its own, seeded by the pair: one shared generator drew them in the order sets of
            # values happened to iterate, so a run's p-values, and a loop near P_MAX, changed with the hash seed)
            rng = random.Random(f"{seed}:{a!r}:{b!r}")
            null = []
            for _k in range(SHUFFLES):
                off = rng.uniform(w, max(w + 1, span - w))
                null.append(hits([ix.T0 + (t - ix.T0 + off) % span for t, _s, _i in pts], w)[0] / len(pts))
            nm = sum(null) / len(null)
            p = (1 + sum(1 for x in null if x >= share)) / (1 + len(null))
            if share - nm >= OVER_SHUFFLED and p <= P_MAX:
                # on the trigger's own object, or on one that references it (a node's pods)
                own_b = defaultdict(list)
                for j in atoms[b]:
                    for o in ids[j]:
                        own_b[o].append(ix.times[j])
                direct = sum(1 for t, s, _i in pts
                             if any(any(t + LAG_MIN < u <= t + w for u in own_b.get(o, ())) for o in s)) / len(pts)
                cv = (statistics.pstdev(lags) / statistics.mean(lags)) if len(lags) > 1 and statistics.mean(lags) else 0
                found.append({"direct": direct >= 0.5, "regular": cv < REGULAR_CV,"trigger": a, "reaction": b, "n": len(pts), "share": round(share, 3), "within_s": round(w),
                              "shuffled": round(nm, 3), "p": round(p, 4), "lag_s": round(_median(lags), 1),
                              "_on": {i for _t, _s, i in pts}})
    # one loop per trigger class: triggers whose occurrences land together on the same objects are one, named by its
    # sharpest (the most above its shifted triggers, then the most seen): a coarse value holding a specific one (an
    # event about a node, of which a node not ready is one) never takes its loop (the order was the count's alone,
    # its ties the order sets of values happened to iterate: a run's loops changed with the hash seed)
    found.sort(key=lambda x: (-round(x["share"] - x["shuffled"], 2), -x["n"], x["lag_s"], repr(x["trigger"]),
                              repr(x["reaction"])))
    loops: list[dict] = []
    for x in found:
        a = x["trigger"]
        home = None
        for lp in loops:
            if a == lp["trigger"] or _together(ix, ids, atoms[a], atoms[lp["trigger"]]):
                home = lp
                break
        if home is None:
            home = {"shape": "reaction", "trigger": a, "triggers": [a], "reactions": [], "n": x["n"],
                    "covers": cover.get(a)}
            loops.append(home)
        elif a not in home["triggers"]:
            home["triggers"].append(a)
        if x["trigger"] == home["trigger"] or not any(r["reaction"] == x["reaction"] for r in home["reactions"]):
            home["reactions"].append({k: v for k, v in x.items() if k not in ("_on",)})
    out = []
    for lp in loops:
        rs = [r for r in lp["reactions"] if r["trigger"] == lp["trigger"]] or lp["reactions"]
        # what it does: of the reactions landing about as often, the first one written as the trigger is (a reason
        # answering a reason: what the record says was done, not a status that changes with it); else the most
        # specific (the rarest value), the first of those
        top = max(r["share"] for r in rs)
        near = [r for r in rs if r["share"] >= 0.8 * top]
        same = [r for r in near if r["reaction"][1] == lp["trigger"][1]]
        first = (min(same, key=lambda r: r["lag_s"]) if same else
                 min(near, key=lambda r: (len(atoms[r["reaction"]]), r["lag_s"])))
        lp.update({"acts": first["reaction"], "lag_s": first["lag_s"], "share": first["share"],
                   "direct": first["direct"], "regular": first["regular"],
                   "shuffled": first["shuffled"], "p": first["p"], "sign": +1, "every_s": None,
                   "says": f"{_atom_words(first['reaction'])} follows {_atom_words(lp['trigger'])} on the same object "
                           f"after {first['share']:.0%} of {lp['n']} (shifted at random: {first['shuffled']:.0%}), "
                           f"median {first['lag_s']:g} s"})
        out.append(lp)
    # a trigger that is another loop's reaction (the same records, on the same objects) is that loop's valve acting
    # on: its reactions are the valve's effects, said on that loop, never a loop of their own
    for lp in out:
        lp["strong"] = (lp["n"] >= STRONG_N and lp["share"] >= STRONG_SHARE and lp["shuffled"] <= STRONG_SHUFFLED
                        and (lp.get("covers") or 0) <= STRONG_COVERS)
        if lp["strong"]:
            _busy(ix, atoms, ids, ups, lp, seed)

    def sharp(lp):
        return round(lp["share"] - lp["shuffled"], 2)
    # (folded only into a loop at least as far above its shifted triggers: a sharp loop whose trigger lands near a
    # loose candidate's common act, a pod's every MODIFIED, was folded into it and never drafted, which loops depended
    # on the order they came in; one on too many of its objects to draft is still a loop its valve's effects belong to)
    drop = set()
    for k, lp in enumerate(out):
        for m, other in enumerate(out):
            if m == k or m in drop or k in drop or sharp(other) < sharp(lp):
                continue
            if _together(ix, ids, atoms[lp["trigger"]], atoms[other["acts"]], within=CHAIN):
                other.setdefault("then", []).append(lp["says"])
                drop.add(k)
                break
    return [lp for k, lp in enumerate(out) if k not in drop]


def _busy(ix: Index, atoms: dict, ids, ups, lp: dict, seed: int) -> None:
    """A pipeline is no loop: when the act follows the trigger's object's own records as often as it follows the trigger
    (a bot's push and then its branch deleted, both in the bursts its object is busy in), the act answers the object's
    activity, never the condition the trigger marks. The null: each trigger moved to one of its object's other records
    (never one carrying the trigger or the act), ``SHUFFLES`` draws seeded by the loop; it must beat them as it beat its
    shifted triggers (``OVER_SHUFFLED``, ``P_MAX``), else it is a candidate, said (``busy``)."""
    a, b = lp["trigger"], lp["acts"]
    w = next((r["within_s"] for r in lp["reactions"] if r["trigger"] == a and r["reaction"] == b), None)
    if w is None:
        return
    skip = set(atoms[a]) | set(atoms[b])
    own_b = defaultdict(list)
    for j in atoms[b]:
        for o in ups[j]:
            own_b[o].append(ix.times[j])
    for v in own_b.values():
        v.sort()
    def hit(t, s):
        """The first act on one of ``s`` within the window after ``t``, or None."""
        first = None
        for o in s:
            ts = own_b.get(o)
            if ts:
                j = bisect_right(ts, t + LAG_MIN)
                if j < len(ts) and ts[j] <= t + w:
                    first = ts[j] if first is None else min(first, ts[j])
        return first
    pts = [(ix.times[i], ids[i]) for i in atoms[a]]
    share = sum(hit(t, s) is not None for t, s in pts) / len(pts)
    # (the object's records while a trigger waits for its act are that reaction's own steps, never other activity)
    episodes = defaultdict(list)
    for t, s in pts:
        h = hit(t, s)
        for o in s:
            episodes[o].append((t, h if h is not None else t + w))
    recs = defaultdict(list)                            # each trigger object's other records' times
    for i, s in enumerate(ids):
        if i not in skip:
            t = ix.times[i]
            for o in s & episodes.keys():
                if not any(u <= t <= v for u, v in episodes[o]):
                    recs[o].append(t)
    usable = [(t, s) for t, s in pts if any(recs.get(o) for o in s)]
    if not usable:
        return                                          # (its object has no other records: no activity to answer)
    rng = random.Random(f"{seed}:busy:{a!r}:{b!r}")
    null = []
    for _k in range(SHUFFLES):
        h = 0
        for _t, s in usable:
            o = rng.choice(sorted(o for o in s if recs.get(o)))
            h += hit(rng.choice(recs[o]), s) is not None
        null.append(h / len(usable))
    nm = sum(null) / len(null)
    p = (1 + sum(1 for x in null if x >= share)) / (1 + len(null))
    lp["busy"] = round(nm, 3)
    lp["busy_p"] = round(p, 4)
    if share - nm < OVER_SHUFFLED or p > P_MAX:
        lp["strong"] = False
        lp["says"] += (f"; but it follows its object's other records as often ({nm:.0%}): a sequence its object goes "
                       f"through, not an answer to {_atom_words(a)}")


def _together(ix: Index, ids, ea: list[int], eb: list[int], within: float = 120.0) -> bool:
    """Most occurrences of one trigger have one of the other within ``within`` on an object they share."""
    tb = defaultdict(list)
    for i in eb:
        for o in ids[i]:
            tb[o].append(ix.times[i])
    for v in tb.values():
        v.sort()
    n = 0
    for i in ea:
        t = ix.times[i]
        for o in ids[i]:
            ts = tb.get(o)
            if ts:
                j = bisect_left(ts, t - within)
                if j < len(ts) and ts[j] <= t + within:
                    n += 1
                    break
    return n >= 0.6 * len(ea)


def _atom_words(a: tuple) -> str:
    fm, p, v = a
    return f"{fm} {p.removeprefix('data.')} = {v}"


# ---------------------------------------------------------------------------------------------------------- all

def find(events: list[dict]) -> dict:
    ix = Index(events)
    return {"objects": ix.describe(), "convergence": convergence(ix), "scalers": [], "laws": object_laws(ix),
            "reactions": reactions(ix), "_index": ix}
