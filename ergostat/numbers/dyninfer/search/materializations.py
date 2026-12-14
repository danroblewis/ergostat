"""The materialization layer of the joint structure search: materializations as specs it can change (a key on kinds of event and
a rule for the state), the key evidence its proposers read, and the materialization layer's bits (``projinfer.score.judge``,
unchanged) of any set of materializations.

**A materialization** is either *given* (``{"name", "members": {event id: {object: state}}}``, modelling2's or the
owner's, as the search found it) or a *spec* the search wrote::

    {"name": N, "key": {FAMILY: PATH}, "rule": "type" | "field", "field": PATH, "values": {VALUE: STATE},
     "states": {FAMILY: STATE}, "inferred": True, "evidence": {...}}

``FAMILY`` is ``source/type``; ``PATH`` a flattened path into the event (``data.customer``). By ``type``, an event's
state is its family's (``states``); by ``field``, an event whose ``field`` holds one of ``values`` sets its object's
state to that value's, and every other event of the materialization is about its object and leaves its state as it was (a
customer's other requests). A given materialization is turned into a spec when it is changed (``derive``: the path each of
its families names its objects by, the state each sets), so a re-key, split or merge of it is a spec too.

**Key evidence** (``Profiles``): each field of each family profiled on values alone (never a field's name for its
meaning: a path is only an identity, the same name-blind): how many events carry it, distinct values per event, how
many of its values recur in other families (an object's lifecycle crosses families), how many families carry the
path at all (a field every event has is the record's, not an object's), and whether its values come once an object
(a step of a lifecycle: the state rule ``field`` reads those). Fields that name objects are grouped by their values'
overlap into object kinds (``groups``): the candidate materializations.

**The bits** (``Judge``): the events as ``projinfer.score.entry`` rows under a set of materializations, judged by
``score.judge`` with the search's starting materializations' reference (``score.reference``: their lifecycles, and the
classes that come once an object, kept only where every kind of the candidate that holds a class holds it once: a
request is received once, its customer many times) and ``score.prior``. An event in several materializations is coded once (the judge's rule). Cached by the
set's signature. Standard library only."""

from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict

from ...projinfer import score as sc
from ...projinfer.infer import keyable

OVERLAP = 0.5           # two fields name one kind of object when this share of the fewer's values are the other's
CATEGORICAL = 40        # a field of at most this many values may be a state field
ONCE = 0.9              # a value of a field comes once an object in this share of its objects: a step of a lifecycle
LEAST_ONCE = 2          # ... and a state field has at least this many such values
LEAST_OBJECTS = 3       # a kind of object of fewer objects is none (a constant, a host or two)


def fam_of(e: dict) -> str:
    return f"{e.get('source')}/{e.get('type')}"


def flat(d, pre: str = "data", out: dict | None = None) -> dict:
    """An event's values by path (``data.x.y``), each as text; lists left out."""
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            flat(v, f"{pre}.{k}", out)
    elif not isinstance(d, list) and d is not None:
        out[pre] = str(d)
    return out


class Events:
    """The events the search reads (time order), each with its family and flattened values."""

    def __init__(self, events: list[dict]):
        self.events = sorted(events, key=lambda e: (float(e["time"]), str(e["id"])))
        self.ids = [e["id"] for e in self.events]
        self.ix = {e: i for i, e in enumerate(self.ids)}
        self.times = [float(e["time"]) for e in self.events]
        self.fams = [fam_of(e) for e in self.events]
        self.vals = [flat(e.get("data")) for e in self.events]
        self.by_fam: dict = defaultdict(list)
        for i, f in enumerate(self.fams):
            self.by_fam[f].append(i)
        self.n_fields = len({p for v in self.vals for p in v})


# ---------------------------------------------------------------- specs and members


def is_spec(p: dict) -> bool:
    """A materialization the search can say (a key on kinds of event), not one given as its members."""
    return isinstance(p.get("key"), dict)


def members(spec: dict, ev: Events) -> dict:
    """``{event id: {object: state or None}}`` of a spec over the events (None: about the object, its state left),
    its states renamed as ``spec["rename"]`` says (two states merged)."""
    ren = spec.get("rename") or {}
    got = _members(spec, ev)
    if ren:
        got = {e: {o: ren.get(s, s) for o, s in objs.items()} for e, objs in got.items()}
    return got


def _members(spec: dict, ev: Events) -> dict:
    out: dict = {}
    if not is_spec(spec):
        return {e: dict(o) for e, o in spec["members"].items() if e in ev.ix}
    key = spec["key"]
    cur: dict = {}
    rule = spec.get("rule", "type")
    for i, f in enumerate(ev.fams):
        path = key.get(f)
        if path is None:
            continue
        o = ev.vals[i].get(path)
        if o is None:
            continue
        if rule == "field":
            v = ev.vals[i].get(spec["field"])
            st = spec["values"].get(v) if v is not None else None
            if st is not None:
                cur[o] = st
            out[ev.ids[i]] = {o: cur.get(o)}
        else:
            st = (spec.get("states") or {}).get(f)
            if st is None:
                st = f.split("/", 1)[1] if "/" in f else f
            out[ev.ids[i]] = {o: st}
    return out


def key_paths(p: dict, ev: Events) -> dict:
    """``{family: path}``: the path each family of a materialization names its objects by (a spec's own; a given
    materialization's read off its members: the path whose value is the object, most often)."""
    if is_spec(p):
        return dict(p["key"])
    seen: dict = defaultdict(Counter)
    n: Counter = Counter()
    for eid, objs in (p.get("members") or {}).items():
        i = ev.ix.get(eid)
        if i is None:
            continue
        f = ev.fams[i]
        if n[f] >= 200:
            continue
        n[f] += 1
        for o in objs:
            for path, v in ev.vals[i].items():
                if v == str(o):
                    seen[f][path] += 1
    return {f: c.most_common(1)[0][0] for f, c in seen.items() if c}


def derive(p: dict, ev: Events) -> dict | None:
    """A given materialization as a spec (its key paths, the state each family sets when it sets one alone), or None when
    its states are not its families' (a state field the spec cannot say: it is kept as given)."""
    if is_spec(p):
        return dict(p)
    kp = key_paths(p, ev)
    if not kp:
        return None
    st: dict = defaultdict(Counter)
    for eid, objs in (p.get("members") or {}).items():
        i = ev.ix.get(eid)
        if i is None:
            continue
        for s in objs.values():
            if s is not None:
                st[ev.fams[i]][str(s)] += 1
    states = {}
    for f, c in st.items():
        s, k = c.most_common(1)[0]
        if k < 0.95 * sum(c.values()):
            return None
        states[f] = s
    return {"name": p["name"], "key": kp, "rule": "type", "states": states, "inferred": p.get("inferred", True),
            "from": p["name"]}


def signature(projs: list[dict]) -> str:
    """A set of materializations' identity (what they key and how they say state)."""
    parts = []
    for p in sorted(projs, key=lambda p: str(p["name"])):
        if is_spec(p):
            parts.append(repr((p["name"], sorted(p["key"].items()), p.get("rule"), p.get("field"),
                               sorted((p.get("values") or {}).items()), sorted((p.get("states") or {}).items()),
                               sorted((p.get("rename") or {}).items()))))
        else:
            parts.append(repr((p["name"], "given", len(p.get("members") or {}),
                               p.get("_sig") or "")))
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def keys_of(p: dict, ev: Events) -> set:
    """The (family, path) pairs a materialization keys its objects by (owner's rule: a key is one materialization's)."""
    return set(key_paths(p, ev).items())


# ---------------------------------------------------------------- key evidence


class Profiles:
    """Each (family, path)'s profile on the events' values, and the object kinds its key-like fields make."""

    FEATURES = ("share", "uniq", "multi", "coverage", "span")

    def __init__(self, ev: Events):
        self.ev = ev
        fams = list(ev.by_fam)
        self.values: dict = {}               # (fam, path) -> Counter of values
        self.first: dict = {}                # value -> first time, last time (across every field)
        carry: dict = defaultdict(set)       # path -> families carrying it
        fam_of_val: dict = defaultdict(set)  # value -> families
        for f in fams:
            for i in ev.by_fam[f]:
                t = ev.times[i]
                for path, v in ev.vals[i].items():
                    self.values.setdefault((f, path), Counter())[v] += 1
                    carry[path].add(f)
                    fam_of_val[v].add(f)
                    a = self.first.get(v)
                    self.first[v] = (t, t) if a is None else (a[0], t)
        span = max(1.0, ev.times[-1] - ev.times[0]) if ev.times else 1.0
        self.profile: dict = {}
        for (f, path), c in self.values.items():
            n = sum(c.values())
            nf = len(ev.by_fam[f])
            d = len(c)
            multi = sum(1 for v in c if len(fam_of_val[v]) >= 2) / d
            spans = sorted((self.first[v][1] - self.first[v][0]) / span for v in c)
            frac = sum(1 for v in list(c)[:200] if _measured(v)) / min(200, d)
            lvl = _level([ev.vals[i].get(path) for i in ev.by_fam[f]], d / max(1, n))
            # (whole numbers recurring all along the record are counts, not names: a desired count; a ticket's number
            # lives a while and is done)
            whole = _whole(list(c))
            lvl = lvl or (spans[len(spans) // 2] >= 0.5 and whole)
            # (a whole number read too few times to tell a count from a name is not taken as a name yet; one that
            # repeats over a small range from nought or one, most of the range taken, counts something: a queue's
            # depth read every 15 minutes was keyed as objects by a record of 9 to 19 of its readings)
            lvl = lvl or (whole and (n < LEAST_READ or _counting(list(c), d / max(1, n))))
            # (what could name an object at all: projinfer's rule, never a time, a quantity with its unit, a fraction)
            named = sum(1 for v in list(c)[:200] if keyable(v)) / min(200, d)
            self.profile[(f, path)] = {"share": n / max(1, nf), "uniq": d / max(1, n), "multi": multi,
                                       "coverage": len(carry[path]) / max(1, len(fams)),
                                       "span": spans[len(spans) // 2], "n": n, "distinct": d, "measured": frac,
                                       "level": lvl, "keyable": named}

    def vector(self, k) -> list[float]:
        p = self.profile[k]
        return [p[x] for x in self.FEATURES]

    def once_values(self, fams: list[str], key: dict, field: str) -> dict:
        """``{value: (share of its objects it comes once to, its objects)}`` of a field on these families' events,
        objects named by ``key``."""
        per: dict = defaultdict(Counter)            # (value, family) -> object -> times
        for f in fams:
            for i in self.ev.by_fam.get(f, ()):
                v = self.ev.vals[i].get(field)
                o = self.ev.vals[i].get(key.get(f, ""))
                if v is None or o is None:
                    continue
                per[(v, f)][o] += 1
        out: dict = {}
        for (v, f), c in per.items():
            # (once an object in each kind of event that carries it: a request received and then completed is one
            # step of its customer's, said twice)
            share = sum(1 for k in c.values() if k == 1) / max(1, len(c))
            a = out.get(v)
            out[v] = (share, len(c)) if a is None else (min(a[0], share), max(a[1], len(c)))
        return out


def _level(vs: list, uniq: float, near: float = 0.1, most: float = 0.7) -> bool:
    """A number read again and again (a level: a queue's depth, a pool's busy count), not a name: whole numbers that
    repeat (fewer than half of them new) and move by small steps from one event of the family to the next (within
    ``near`` of their range in ``most`` of the steps). A ticket's number repeats on its own events but jumps between
    objects; a pool's numbered members jump too."""
    xs = []
    for v in vs:
        if v is None:
            continue
        try:
            xs.append(float(v))
        except ValueError:
            return False
    if len(xs) < 10 or uniq >= 0.5:
        return False
    span = max(xs) - min(xs)
    if span <= 0:
        return False
    steps = [abs(b - a) <= near * span for a, b in zip(xs, xs[1:])]
    if sum(steps) >= most * len(steps):
        return True
    # (a whole number that rises and falls from one reading to the next, as a level does: each nearer the one before
    # it than two of its readings at random are (von Neumann's ratio, the mean squared step over the variance, under
    # SMOOTH: a lag-one autocorrelation above a half). A queue's depth read every 15 minutes moves by a few each
    # reading, more than ``near`` of its range, and was keyed as objects by a 300-event record; names in any order,
    # or a pool's members in turn, come at a ratio of 1.2 to 2)
    if not all(x == int(x) for x in xs):
        return False
    m = sum(xs) / len(xs)
    var = sum((x - m) ** 2 for x in xs) / len(xs)
    msd = sum((b - a) ** 2 for a, b in zip(xs, xs[1:])) / (len(xs) - 1)
    return var > 0 and msd / var < SMOOTH


SMOOTH = 1.0            # a whole number's von Neumann ratio below this: a level (``_level``)


LEAST_READ = 20         # a whole number's readings in its family before it may name objects (``Profiles``)


def _counting(vs: list, uniq: float) -> bool:
    """Whole numbers that count: repeated (fewer than half of the readings a new value), from nought or one, over a
    range they mostly fill (0 to 15, 12 of its values seen): a level, not a name. A ticket's number starts high and
    leaves gaps."""
    try:
        xs = sorted({int(float(v)) for v in vs})
    except (ValueError, OverflowError):
        return False
    if uniq >= 0.5 or not xs or xs[0] > 1:
        return False
    return len(xs) >= 0.5 * (xs[-1] - xs[0] + 1)


def _whole(vs: list) -> bool:
    try:
        return all(float(v) == int(float(v)) for v in vs[:200])
    except (ValueError, OverflowError):
        return False


def _measured(v: str) -> bool:
    """A value that is a measurement, not a name: a number with a fraction (a latency, a price)."""
    try:
        return float(v) != int(float(v))
    except (ValueError, OverflowError):
        return False


class Prototypes:
    """The prototype proposer's memory (the knn / nearest-centroid / lvq family's role in section 7.1): labelled
    fields as prototypes (the key fields of the materializations already there, and the other fields of their families),
    a candidate field ranked by its nearest prototypes (``K`` of them: a pool's agent is near no record's key, but its
    nearest labelled neighbours say which side it is on), and each prototype moved after a judged move as learning
    vector quantisation moves them: the key prototypes toward the fields of a key whose move paid, away from one whose
    move did not.

    What may be a key at all is a rule, not a vote: values that recur across kinds of event (an object's lifecycle
    crosses them), on fewer than every family (a field every event carries is the record's: a host, a request id), not
    a measurement (a number with a fraction) nor a level (``_level``: a count read again and again), what could name
    an object at all (``projinfer.infer.keyable``: never a time, a quantity with its unit; aws-sim's readings of one
    minute share their ``data.time`` across kinds of event, and were keyed by it), at least
    ``LEAST_OBJECTS`` of them. The prototypes order the candidates (the cheapest evidence
    first) and learn which pay."""

    K = 3
    DEFAULT_KEY = [1.0, 0.6, 1.0, 0.4, 0.2]

    def __init__(self, prof: Profiles, projs: list[dict], ev: Events):
        self.prof = prof
        self.protos: list = []                  # [vector, label (True: a key)]
        for p in projs:
            kp = key_paths(p, ev)
            for f, path in kp.items():
                if (f, path) in prof.profile:
                    self.protos.append([prof.vector((f, path)), True])
                for (g, q) in prof.profile:
                    if g == f and q != path:
                        self.protos.append([prof.vector((g, q)), False])
        if not any(lab for _, lab in self.protos):
            self.protos.append([list(self.DEFAULT_KEY), True])
        self.lr_win, self.lr_lose = 0.2, 0.05

    def eligible(self, k) -> bool:
        p = self.prof.profile[k]
        return (p["distinct"] >= LEAST_OBJECTS and p["n"] >= 2 * LEAST_OBJECTS and p["multi"] >= 0.5
                and p["coverage"] < 0.99 and p["measured"] < 0.5 and not p["level"] and p["keyable"] >= 0.5)

    def keyness(self, k) -> float:
        """The share of the ``K`` nearest prototypes that are keys (0 to 1)."""
        x = self.prof.vector(k)
        near = sorted(self.protos, key=lambda pr: _dist(x, pr[0]))[: self.K]
        return sum(1 for _, lab in near if lab) / max(1, len(near))

    def is_key(self, k) -> bool:
        return self.eligible(k)

    def learn(self, keys: list, paid: bool) -> None:
        """LVQ: each key prototype nearest one of these fields moved toward it when their move paid, a little away
        when it did not."""
        for k in keys:
            if k not in self.prof.profile:
                continue
            x = self.prof.vector(k)
            pr = min((pr for pr in self.protos if pr[1]), key=lambda pr: _dist(x, pr[0]), default=None)
            if pr is None:
                continue
            lr = self.lr_win if paid else -self.lr_lose
            pr[0] = [a + lr * (b - a) for a, b in zip(pr[0], x)]


def _dist(a, b) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def groups(prof: Profiles, proto: Prototypes) -> list[dict]:
    """The object kinds the key-like fields make: fields joined where their values overlap (``OVERLAP`` of the
    fewer's), each kind ``{"key": {family: path}, "objects": n}`` (a family keeps the path most of its values are
    the kind's)."""
    keys = [k for k in prof.profile if proto.is_key(k)]
    sets = {k: set(prof.values[k]) for k in keys}
    up = {k: k for k in keys}

    def find(x):
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x
    by_val: dict = defaultdict(list)
    for k in keys:
        for v in list(sets[k])[:2000]:
            by_val[v].append(k)
    pair: Counter = Counter()
    for ks in by_val.values():
        if len(ks) > 30:
            continue
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                pair[(a, b) if str(a) < str(b) else (b, a)] += 1
    for (a, b), n in pair.items():
        if n >= OVERLAP * min(len(sets[a]), len(sets[b])):
            up[find(a)] = find(b)
    comp: dict = defaultdict(list)
    for k in keys:
        comp[find(k)].append(k)
    out = []
    for ks in comp.values():
        key: dict = {}
        for f, path in sorted(ks, key=lambda k: -prof.profile[k]["n"]):
            key.setdefault(f, path)
        objs = set().union(*(sets[(f, p)] for f, p in key.items()))
        if len(objs) < LEAST_OBJECTS:
            continue
        out.append({"key": key, "objects": len(objs),
                    "keyness": sum(proto.keyness(k) for k in ks) / len(ks)})
    return sorted(out, key=lambda g: -g["keyness"])


def state_rules(prof: Profiles, fams: list[str], key: dict) -> list[dict]:
    """The ways a kind's state may be said: by its kind of event (``type``), and by each field of a few values
    (``CATEGORICAL``) on its events, not a measurement, ``LEAST_ONCE`` of whose values come once an object to
    ``LEAST_OBJECTS`` objects or more (``field``: those set the state, a step of the lifecycle; the others leave
    it)."""
    out = [{"rule": "type"}]
    paths: Counter = Counter()
    for f in fams:
        for (g, path), c in prof.values.items():
            if g == f and path != key.get(f) and 2 <= len(c) <= CATEGORICAL:
                paths[path] += 1
    for path in paths:
        if any(prof.profile.get((f, path), {}).get("measured", 0) >= 0.5 for f in fams):
            continue
        once = prof.once_values(fams, key, path)
        if len(once) > CATEGORICAL:
            continue
        vals = sorted(v for v, (s, n) in once.items() if s >= ONCE and n >= LEAST_OBJECTS)
        if len(vals) >= LEAST_ONCE and len(vals) < len(once) + 1:
            out.append({"rule": "field", "field": path, "values": {v: v for v in vals}})
    return out


# ---------------------------------------------------------------- the materialization layer's bits


class Judge:
    """``bits(materializations)``: the materialization layer's code of the events under a set of materializations
    (``projinfer.score.judge``), with the reference of the starting set; cached by the set's signature."""

    def __init__(self, ev: Events, base: list[dict]):
        self.ev = ev
        self.cache: dict = {}
        self.ref = sc.reference(self.entries(base))

    def entries(self, projs: list[dict]) -> list[tuple]:
        ev = self.ev
        of: dict = defaultdict(list)
        for p in projs:
            kp = key_paths(p, ev)
            for eid, objs in members(p, ev).items():
                i = ev.ix.get(eid)
                if i is None:
                    continue
                path = kp.get(ev.fams[i])
                for o in objs:
                    of[i].append((p["name"], str(o), (path,) if path else ()))
        out = []
        for i in range(len(ev.ids)):
            got = of.get(i)
            if not got:
                out.append(sc.entry(i, ev.times[i], ev.fams[i], vals=ev.vals[i]))
                continue
            for k, o, key in got:
                out.append(sc.entry(i, ev.times[i], ev.fams[i], k, o, None, ev.vals[i], key))
        return out

    def prior(self, projs: list[dict], entries: list[tuple]) -> float:
        kinds, cls, named = set(), set(), set()
        for e in entries:
            if e[3] is None:
                continue
            kinds.add(e[3])
            cls.add((e[3], e[2]))
            named |= {(e[3], p) for p in e[7]}
        return sc.prior(len(kinds), len(cls), len(named), 0, len(self.ev.by_fam), self.ev.n_fields)

    def bits(self, projs: list[dict]) -> float:
        sig = signature(projs)
        if sig not in self.cache:
            es = self.entries(projs)
            self.cache[sig] = sc.judge(es, self.prior(projs, es), self.reference(es))["bits"]
        return self.cache[sig]

    def reference(self, es: list[tuple]) -> dict:
        """The starting structure's invariants as they hold of a candidate: its lifecycles, and its steps of a
        lifecycle (a class once an object) only where every kind the candidate has holding the class holds it once (a
        request is received once; its customer, many times: a customer is not a request born twice)."""
        own = set(sc.reference(es)["once"])
        return {"once": [c for c in self.ref["once"] if c in own], "lives": dict(self.ref["lives"])}
