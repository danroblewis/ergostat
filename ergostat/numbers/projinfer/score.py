"""The score (modelling2 step 5, docs/proposals/modelling2-inference.md §3): one comparison for every choice between
alternatives, in bits.

A candidate is scored by how short a code it gives the events it is about: the **description length**. Fewer bits is
better; the posterior of one alternative against others is ``2 ** -bits``, normalised (``posterior``).

**Prior** (``prior``): the bits to write the projections down: each projection, each kind of event it takes (one of the
sample's classes), each field it names (its key's, its state's, its attributes': one of the sample's fields) and each
state. Fewer, simpler projections are more likely before any event is seen. What a projection learns from the events
(its transition and value frequencies) is paid for by the likelihood itself, as a prequential code does.

**Likelihood** (``code``): windowed prequential prediction of events after a time ``T``, from counts fitted on the
events before it only. The first ``FIT`` of the events' time is fitted and never scored; the rest is cut into ``WINDOWS``
windows, each scored with counts frozen at its start, then added to them (fit before T, score after T, rolling). Each
event about an object is coded as:

- *new or not*: whether it starts an object;
- *which object, and the time to it*: an existing object's last kind of event (that of the objects that move next),
  the time since it (a bin of doubling widths, given that kind), then which of the objects whose last event is of that
  kind and as long ago (``log2`` of their number); mixed with naming it by its key's frequency, the mixture's weight
  learned. A lifecycle's next event comes at a typical time after its last; a key that names nothing (one object per
  event) or merges objects (a constant) loses here. It is the same whatever states the candidate reads, so a state
  field is judged by what it predicts alone;
- *its kind given its state* (the object's last state: its kind of event, or a state field's value), backed off to the
  kinds' frequencies;
- *its values given the object*: a mixture of the object's last value of the field and the field's frequencies, its
  weight learned per field. Attributes constant per object compress to almost nothing; an object's key is not coded
  again once it is named. A state field, when the candidate has one, is coded by its transitions instead.

An event the candidate does not explain (no object) costs its raw code length: its kind and each value from the
fields' frequencies, a value never seen as a literal (``LIT`` bits a character).

**Constraints** (``code(...)["constraints"]``): objects of the scored windows breaking what the fit showed of the
candidate's own objects: born in a state no object starts in, away from the read's edge (a split piece, or an object
cut in two); a second birth (back in a start state, one no object of the fit came back to: an id reused, two objects
under one key); a move out of a finished state (one three objects of the fit ended in and none left); merges (an
attribute, constant in ``ATTR_OBJECTS`` objects of the fit or more, taking two values in one object). They are read
from the candidate's own fit, so a key that merges objects all along shows none: they catch what changes after the
fit (numbers that restart, a key that stops naming one thing); the likelihood is what tells a merge from the objects.
They are counts, not verdicts: the validator decides what breaks a candidate.

Standard library only. The cost is linear in the events and fields coded, with a ``bisect`` per event; the score is
run on the key search's pass over the sample and the validator's, never per fold of a live event."""

from __future__ import annotations

import math
from bisect import bisect_right, insort
from collections import Counter, defaultdict

LIT = 6.0                  # bits a character of a value never seen costs (a literal: about 64 printable characters)
FIT = 0.5                  # the share of the events' time fitted before any is scored
WINDOWS = 5                # the windows after it, each scored with the counts fitted before it
FIELDS = 32                # fields coded at most (the commonest of the events coded; the rest left alike out of every
                           # alternative: the comparison is fair, only less sharp)
PROJECTION = 16.0          # bits a projection costs before what it names (its name, its query)
ATTR_OBJECTS = 10          # objects of the fit an attribute is seen constant in, before a change of it is a merge
SKIP = frozenset({"id", "causedby", "seq", "time", "type", "source"})   # an event's own id and time are coded alike by
                           # every alternative, its type and source by its kind


def literal(v: str) -> float:
    """A value never seen, spelt out: its characters and its length (Elias gamma)."""
    n = len(v)
    return LIT * n + 2 * math.log2(n + 1) + 1


class Table:
    """Frequencies of symbols in contexts, frozen while a window is scored (``add`` is pending until ``flush``): the
    probability of a symbol seen is its count over the context's total plus its distinct symbols (PPM's method C);
    one never seen escapes, at the distinct symbols' share, to ``fallback`` bits."""

    __slots__ = ("c", "n", "d", "pend")

    def __init__(self):
        self.c: dict = {}
        self.n: Counter = Counter()
        self.d: Counter = Counter()
        self.pend: list = []

    def bits(self, ctx, sym, fallback: float) -> float:
        n = self.n.get(ctx)
        if not n:
            return fallback
        d = self.d[ctx]
        k = self.c.get((ctx, sym))
        if k:
            return math.log2((n + d) / k)
        return math.log2((n + d) / d) + fallback

    def add(self, ctx, sym) -> None:
        self.pend.append((ctx, sym))

    def flush(self) -> None:
        c, n, d = self.c, self.n, self.d
        for ctx, sym in self.pend:
            k = c.get((ctx, sym), 0)
            if not k:
                d[ctx] += 1
            c[(ctx, sym)] = k + 1
            n[ctx] += 1
        self.pend.clear()


def mix(lam: float, a: float, b: float) -> float:
    """The bits of a symbol under a mixture of two codes giving it ``a`` and ``b`` bits, the first weighted ``lam``."""
    p = (lam * 2.0 ** -a if a != math.inf else 0.0) + (1 - lam) * 2.0 ** -b
    return -math.log2(max(p, 1e-300))


def _bin(gap: float) -> int:
    """A gap's bin: 0 under a second, then doubling widths ([1, 2), [2, 4), ...)."""
    return int(gap).bit_length() if gap >= 1 else 0


def _bounds(b: int) -> tuple[float, float]:
    return (0.0, 1.0) if b == 0 else (float(1 << (b - 1)), float(1 << b))


NEW = "\x00new"


def code(stream: list[tuple], key_fields=(), state_field: str | None = None, fields=None, fit: float = FIT,
         windows: int = WINDOWS) -> dict:
    """The events' code length under a candidate. ``stream``: ``(time, object, kind, state, values)`` per event, in any
    order (sorted here by time): ``object`` the object it is about (None: unexplained), ``kind`` its kind of event,
    ``state`` the object's state after it (None: its kind), ``values`` ``{field: value}``. ``key_fields``: the fields
    naming the object (not coded again once it is named). ``state_field``: the field the states are read from (coded by
    its transitions). ``fields``: the fields coded (default: the commonest ``FIELDS``).

    Returns ``{bits, events, raw, parts, objects, constraints}``: the scored events' bits, their number, the bits the
    same events cost raw (no object: the null), the bits by part, the objects scored, the constraint counts."""
    ev = sorted(stream, key=lambda x: x[0])
    if not ev:
        return {"bits": 0.0, "events": 0, "raw": 0.0, "parts": {}, "objects": 0, "constraints": {}}
    if fields is None:
        have = Counter(f for x in ev[:: max(1, len(ev) // 2000)] for f in x[4])
        fields = [f for f, _ in have.most_common() if f not in SKIP][:FIELDS]
    fields = [f for f in fields if f not in SKIP]
    key_fields = set(key_fields)
    t0, t1 = ev[0][0], ev[-1][0]
    span = t1 - t0
    cut = t0 + fit * span
    bounds = [cut + (k + 1) * (t1 - cut) / windows for k in range(windows)]
    bounds[-1] = math.inf
    kinds = Table()          # (state) -> kind; ("*") -> kind
    news = Table()           # whether an event starts an object
    who = Table()            # the last kind of event of the object that moves next
    gaps = Table()           # (state) -> gap bin
    same = Table()           # (field) -> its value the object's last
    raw = Table()            # (field) -> value
    trans = Table()          # (state) -> next state (a state field's values)
    objs = Table()           # the object named by its key's frequency (the other way to say which)
    how = Table()            # which of the two ways says it
    K = math.log2(len({x[2] for x in ev}) + 1)
    last: dict = {}          # object -> [state, time, {field: value}, states visited, last kind]
    at: dict = {}            # kind -> sorted last times of the objects whose last event is of it
    parts = Counter()
    rawbits = 0.0
    scored = 0
    w = -1                   # the window being scored (-1: the fit)
    seen_obj: set = set()
    # the fit's start and finished states (constraints) and attributes, read once the fit is done
    first_states: Counter = Counter()
    left_states: set = set()
    again: set = set()       # states objects came back to in the fit (a cycle: never a birth)
    ended: Counter = Counter()
    starts: set = set()
    finished: set = set()
    held: dict = defaultdict(set)     # field -> the fit's objects holding it twice or more
    varies: dict = defaultdict(set)   # field -> the fit's objects in which it changed
    attrs: set = set()
    cons: dict = {"unborn": set(), "second birth": set(), "after finished": set(), "merges": set()}
    edge = span * 0.02       # (an object first seen this near the read's start may have begun before it)

    def flush_all():
        for t in (kinds, news, who, gaps, same, raw, trans, objs, how):
            t.flush()

    for t, obj, kind, state, vals in ev:
        if w < 0 and t >= cut:
            flush_all()
            w = 0
            # (the fit's constraints: a start is where most objects first seen away from the edge begin; finished, a
            # state three objects or more ended in and none ever left)
            for o in last.values():
                if o[1] < cut - edge:
                    ended[o[0]] += 1
            n_first = sum(first_states.values())
            starts = {s for s, k in first_states.items() if k >= 0.1 * n_first and s not in again}
            finished = {s for s, k in ended.items() if k >= 3 and s not in left_states}
            attrs = {f for f, os_ in held.items() if len(os_) >= ATTR_OBJECTS and len(varies[f]) <= 0.05 * len(os_)}
        while w >= 0 and t >= bounds[w]:
            flush_all()
            w += 1
        scoring = w >= 0
        b = 0.0
        # (the null: every event raw)
        r = K if not kinds.n.get("*") else kinds.bits("*", kind, K)
        for f in fields:
            v = vals.get(f)
            if v is not None:
                r += raw.bits(f, v, literal(v))
        if obj is None:
            b = r
            if scoring:
                parts["unexplained"] += r
        else:
            o = last.get(obj)
            if o is None:
                b += news.bits(None, True, 1.0)
                ctx = NEW
                o_vals = {}
            else:
                b += news.bits(None, False, 1.0)
                ctx = o[0]
                # which object: by its last kind of event and the time since it (the same for every state the
                # candidate reads, so that a state field is judged by what it predicts alone), or by its key's
                # frequency: a mixture of the two, its weight learned
                ik = o[4]
                b_who = who.bits(None, ik, K)
                g = _bin(t - o[1])
                b_gap = gaps.bits(ik, g, math.log2(32))
                lo, hi = _bounds(g)
                lst = at.get(ik) or []
                n_in = bisect_right(lst, t - lo) - bisect_right(lst, t - hi)
                b_ix = math.log2(max(1, n_in))
                by_time = b_who + b_gap + b_ix
                by_key = objs.bits(None, obj, literal(str(obj)))
                way = by_time <= by_key
                lam = 2.0 ** -how.bits(None, True, 1.0)
                b_which = mix(lam, by_time, by_key)
                b += b_which
                if scoring:
                    parts["which"] += b_which
                o_vals = o[2]
            b_kind = kinds.bits(ctx, kind, kinds.bits("*", kind, K))
            b += b_kind
            b_vals = 0.0
            for f in fields:
                v = vals.get(f)
                if v is None:
                    continue
                if f == state_field:
                    b_vals += trans.bits(ctx, v, raw.bits(f, v, literal(v)))
                    continue
                if o is not None and f in key_fields:
                    continue
                pv = o_vals.get(f)
                if pv is None:
                    b_vals += raw.bits(f, v, literal(v))
                else:
                    # the object's last value, or one from the field's frequencies: a mixture, its weight learned
                    lam = 2.0 ** -same.bits(f, True, 1.0)
                    b_vals += mix(lam, 0.0, raw.bits(f, v, literal(v))) if pv == v else \
                        mix(lam, math.inf, raw.bits(f, v, literal(v)))
            b += b_vals
            if scoring:
                parts["kind"] += b_kind
                parts["values"] += b_vals
            # the object after it
            new_state = state if state is not None else kind
            if o is None:
                born_edge = t - t0 < edge
                o = [new_state, t, {}, {new_state}, kind]
                last[obj] = o
                if not scoring:
                    if not born_edge:
                        first_states[new_state] += 1
                else:
                    seen_obj.add(obj)
                    if starts and new_state not in starts and not born_edge:
                        cons["unborn"].add(obj)
            else:
                lst = at.get(o[4])
                if lst:
                    i = bisect_right(lst, o[1]) - 1
                    if i >= 0 and lst[i] == o[1]:
                        del lst[i]
                if new_state != o[0]:
                    if not scoring:
                        left_states.add(o[0])
                        if new_state in o[3]:
                            again.add(new_state)
                    else:
                        if o[0] in finished:
                            cons["after finished"].add(obj)
                        if new_state in starts and new_state in o[3]:
                            cons["second birth"].add(obj)
                    o[3].add(new_state)
                if scoring:
                    seen_obj.add(obj)
                o[0], o[1], o[4] = new_state, t, kind
            insort(at.setdefault(kind, []), t)
            for f in fields:
                v = vals.get(f)
                if v is None or f in key_fields or f == state_field:
                    continue
                pv = o[2].get(f)
                if pv is not None:
                    same.add(f, pv == v)
                    if not scoring:
                        held[f].add(obj)
                        if pv != v:
                            varies[f].add(obj)
                    elif f in attrs and pv != v:
                        cons["merges"].add(obj)
                o[2][f] = v
            if state_field is not None and vals.get(state_field) is not None:
                trans.add(ctx, vals[state_field])
            news.add(None, ctx == NEW)
            objs.add(None, obj)
            if ctx != NEW:
                who.add(None, ik)
                gaps.add(ik, g)
                how.add(None, way)
            kinds.add(ctx, kind)
        kinds.add("*", kind)
        for f in fields:
            v = vals.get(f)
            if v is not None:
                raw.add(f, v)
        if scoring:
            scored += 1
            rawbits += r
    if w < 0:                                      # (nothing after the fit: no window scored)
        return {"bits": 0.0, "events": 0, "raw": 0.0, "parts": {}, "objects": 0, "constraints": {}}
    cons = {k: len(v) for k, v in cons.items() if v}
    bits = sum(parts.values())
    return {"bits": bits, "events": scored, "raw": rawbits, "parts": {k: round(v, 1) for k, v in parts.items()},
            "objects": len(seen_obj), "constraints": cons, "starts": sorted(map(str, starts))[:20],
            "finished": sorted(map(str, finished))[:20], "attributes": sorted(attrs)[:40]}


def prior(projections: int, kinds: int, fields_named: int, states: int, n_classes: int, n_fields: int) -> float:
    """The bits to write the projections down: each projection, each kind of event (one of the sample's classes), each
    field named (key, state, attributes: one of the sample's fields), each state."""
    return (PROJECTION * projections + kinds * math.log2(n_classes + 1) + fields_named * math.log2(n_fields + 1)
            + states * math.log2(states + 1))


def posterior(lengths: dict) -> dict:
    """Each alternative's posterior probability from its total bits (prior + likelihood): ``2 ** -bits``, normalised."""
    if not lengths:
        return {}
    m = min(lengths.values())
    w = {k: 2.0 ** -(v - m) for k, v in lengths.items()}
    z = sum(w.values())
    return {k: x / z for k, x in w.items()}


def best(lengths: dict):
    """The alternative of fewest bits, and its posterior against the others."""
    if not lengths:
        return None, 0.0
    k = min(lengths, key=lambda x: (lengths[x], str(x)))
    return k, posterior(lengths)[k]
