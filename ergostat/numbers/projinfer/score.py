"""The score (modelling2 step 5, docs/proposals/modelling2-inference.md §3): one comparison for every choice between
alternatives, in bits.

A candidate is scored by how short a code it gives the events it is about: the **description length**. Fewer bits is
better; the posterior of one alternative against others is ``2 ** -bits``, normalised (``posterior``).

**Prior** (``prior``): the bits to write the materializations down: each materialization, each kind of event it takes (one of the
sample's classes), each field it names (its key's, its state's, its attributes': one of the sample's fields) and each
state. Fewer, simpler materializations are more likely before any event is seen. What a materialization learns from the events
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
MATERIALIZATION = 16.0          # bits a materialization costs before what it names (its name, its query)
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
         windows: int = WINDOWS, detail: bool = False) -> dict:
    """The events' code length under a candidate. ``stream``: ``(time, object, kind, state, values)`` per event, in any
    order (sorted here by time): ``object`` the object it is about (None: unexplained), ``kind`` its kind of event,
    ``state`` the object's state after it (None: its kind), ``values`` ``{field: value}``. ``key_fields``: the fields
    naming the object (not coded again once it is named). ``state_field``: the field the states are read from (coded by
    its transitions). ``fields``: the fields coded (default: the commonest ``FIELDS``).

    Returns ``{bits, events, raw, parts, objects, constraints}``: the scored events' bits, their number, the bits the
    same events cost raw (no object: the null), the bits by part, the objects scored, the constraint counts.

    An event may carry a sixth and a seventh element, the kind of object it is about and its index (``judge``'s
    stream); with ``detail`` the result also holds ``scored`` (each scored event's ``(index, kind, bits, fresh)``:
    fresh, its object first seen after the fit, the held-out prediction) and ``broken`` (each object breaking a
    constraint other than "unborn", and its scored events)."""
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
    scored_ev: list = []     # (detail) each scored event's index, kind of object, bits, and whether its object is fresh
    timed: set = set()       # the objects whose last time is in ``at`` (an event's first object, once or more)
    fresh: set = set()
    per_obj: Counter = Counter()

    def flush_all():
        for t in (kinds, news, who, gaps, same, raw, trans, objs, how):
            t.flush()

    for x in ev:
        t, obj, kind, state, vals = x[:5]
        pk = x[5] if detail and len(x) > 5 else None
        ix = x[6] if detail and len(x) > 6 else None
        # (an event's other objects, after its first: judged, never charged, and teaching nothing the first's code reads)
        lead = not (isinstance(ix, tuple) and len(ix) > 1 and ix[1] is False)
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
                if detail:
                    scored_ev.append((ix, pk, b, False))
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
                if scoring and lead:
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
                if o is None and f == KEY:
                    continue           # (a new object's id: its key fields are coded beside it, as values)
                pv = o_vals.get(f)
                if pv is None:
                    b_vals += raw.bits(f, v, literal(v))
                else:
                    # the object's last value, or one from the field's frequencies: a mixture, its weight learned
                    lam = 2.0 ** -same.bits(f, True, 1.0)
                    b_vals += mix(lam, 0.0, raw.bits(f, v, literal(v))) if pv == v else \
                        mix(lam, math.inf, raw.bits(f, v, literal(v)))
            b += b_vals
            if scoring and lead:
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
                lst = at.get(o[4]) if (lead or obj in timed) else None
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
            if lead or obj in timed:
                insort(at.setdefault(kind, []), t)
                timed.add(obj)
            for f in fields:
                v = vals.get(f)
                if v is None or f in key_fields or f == state_field:
                    continue
                pv = o[2].get(f)
                if pv is not None:
                    if lead:
                        same.add(f, pv == v)
                    if not scoring:
                        held[f].add(obj)
                        if pv != v:
                            varies[f].add(obj)
                    elif f in attrs and pv != v:
                        cons["merges"].add(obj)
                o[2][f] = v
            if lead and state_field is not None and vals.get(state_field) is not None:
                trans.add(ctx, vals[state_field])
            if detail and scoring:
                if ctx == NEW:
                    fresh.add(obj)
                per_obj[obj] += 1
                scored_ev.append((ix, pk, b, obj in fresh))
            if lead:
                news.add(None, ctx == NEW)
                objs.add(None, obj)
                if ctx != NEW:
                    who.add(None, ik)
                    gaps.add(ik, g)
                    how.add(None, way)
                kinds.add(ctx, kind)
        if not lead:
            continue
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
    out_detail = {}
    if detail:
        out_detail = {"scored": scored_ev,
                      "broken": {o: per_obj[o] for c, os_ in cons.items() if c != "unborn" for o in os_}}
    cons = {k: len(v) for k, v in cons.items() if v}
    bits = sum(parts.values())
    return {**out_detail, "bits": bits, "events": scored, "raw": rawbits, "parts": {k: round(v, 1) for k, v in parts.items()},
            "objects": len(seen_obj), "constraints": cons, "starts": sorted(map(str, starts))[:20],
            "finished": sorted(map(str, finished))[:20], "attributes": sorted(attrs)[:40]}


def prior(materializations: int, kinds: int, fields_named: int, states: int, n_classes: int, n_fields: int) -> float:
    """The bits to write the materializations down: each materialization, each kind of event (one of the sample's classes), each
    field named (key, state, attributes: one of the sample's fields), each state."""
    return (MATERIALIZATION * materializations + kinds * math.log2(n_classes + 1) + fields_named * math.log2(n_fields + 1)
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


# ---- the shared score of a whole structure (every strategy's: modelling_annealing, _crossentropy, _oneplusone,
# _evolution_strategies, the relaxation's gradient, spsa and kiefer_wolfowitz): one code of every event, the blunt
# invariants and the held-out prediction (docs/MODELLING2.md, "The score every strategy climbs")

KEY = "\x00key"            # the field an explained event's object is coded under, whatever fields its class names it by
FEW = 5                    # a kind of fewer objects than this, each ``COARSE_EVENTS`` events or more: a coarse key
COARSE_EVENTS = 10
RECORDS = 0.95             # objects of one event each at this share of a kind's keyed events or more: records
OVERLAP = 0.3              # the share of the fewer objects two classes of a kind share, for them to meet
ONCE = 0.9                 # a class coming once an object in this share of ten objects or more: a step of a lifecycle
PREDICT_EVENTS = 20        # events of fresh objects a kind needs before its held-out prediction is read
BAD = 3.0                # bits a scored event breaking an invariant costs over its raw code (dearer than unexplained)
MOST = 6000                # events a structure is judged on at most (the newest: the same for every alternative)


def entry(i: int, t: float, cls, kind=None, obj=None, state=None, vals: dict | None = None, key=()) -> tuple:
    """One event as ``judge`` reads it: its index (the same event about several objects: one index), its time, its
    class (kind of event), the kind of object and the object it is about (None, None: unexplained; a kind and no
    object: a keyless event of that kind), its state (None: its class), its values and the fields its object is named
    by in it (coded once, as the object's id, under ``KEY``)."""
    return (i, t, cls, kind, obj, state, vals or {}, tuple(key))


def reference(entries: list[tuple], lives: dict | None = None) -> dict:
    """What the search's own structure (``entries`` under it) shows that a structure judged later must not break:
    ``once``, the classes that come once an object in nine objects of ten (ten objects or more): a step of a lifecycle
    (an order created, a ticket closed); ``lives``, each class of a kind of two classes or more: its lifecycle (two kept
    apart, put in one kind, are two lifecycles merged). ``lives`` given (the search's own drafts) is taken as it is."""
    n: Counter = Counter()
    kinds: dict = defaultdict(set)
    for e in entries:
        if e[3] is None or e[4] is None:
            continue
        n[(e[2], e[3], e[4])] += 1
        kinds[e[3]].add(e[2])
    per: dict = defaultdict(list)
    for (c, k, _), m in n.items():
        per[(c, k)].append(m)
    # (once an object in a kind of ten objects or more, and in every other kind that holds it: an event about an order
    # and its courier is once an order, many times a courier)
    ok: dict = {}
    big: set = set()
    for (c, _), ks in per.items():
        ok[c] = ok.get(c, True) and sum(1 for m in ks if m == 1) >= ONCE * len(ks)
        if len(ks) >= 10:
            big.add(c)
    once = sorted(c for c, v in ok.items() if v and c in big)
    if lives is None:
        homes = Counter(c for cs in kinds.values() for c in cs)
        lives = {c: str(k) for k, cs in kinds.items() if len(cs) >= 2 for c in cs if homes[c] == 1}
    return {"once": once, "lives": dict(lives)}


def _apart(by_cls: dict, per: Counter) -> float:
    """The events of a kind of several classes that are not one kind of object: classes joined where their objects
    meet (``OVERLAP`` of the fewer's), the events of every class outside the largest such component (kinds whose
    objects never meet), and in it half the events of objects only one class names (a join that names nothing)."""
    cs = sorted(by_cls, key=str)
    up = {c: c for c in cs}

    def find(x):
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x
    for i, a in enumerate(cs):
        for b in cs[i + 1:]:
            A, B = by_cls[a], by_cls[b]
            if A and B and len(A & B) / min(len(A), len(B)) >= OVERLAP:
                up[find(a)] = find(b)
    ev = {c: sum(per[o] for o in by_cls[c]) for c in cs}
    size: Counter = Counter()
    for c in cs:
        size[find(c)] += ev[c]
    main = max(size, key=lambda r: (size[r], str(r)))
    bad = float(sum(ev[c] for c in cs if find(c) != main))
    inside = [c for c in cs if find(c) == main]
    if len(inside) >= 2:
        seen: Counter = Counter(o for c in inside for o in by_cls[c])
        bad += 0.5 * sum(per[o] for c in inside for o in by_cls[c] if seen[o] == 1)
    return bad


def blunt(entries: list[tuple], ref: dict | None = None) -> dict:
    """The invariants a structure breaks, as events: per kind of object, all of its events when it is one object (a
    constant key), records (one event an object), or of a coarse key (fewer than ``FEW`` objects, each
    ``COARSE_EVENTS`` events or more: a host, a channel); else its keyless events, its classes whose objects never meet
    and its joins that name nothing (``_apart``), its objects born twice (a class of ``ref['once']`` twice in one
    object: a key that merges objects), and the smaller lifecycles of ``ref['lives']`` merged into it (a run and its
    rollout named by one number), or cut from it (a lifecycle split over kinds whose objects are one another's). And
    every event no kind takes. Returns ``{bad: {kind: events}, parts: {why: events}, unexplained, events, by_kind}``."""
    ref = ref or {}
    once = set(ref.get("once") or ())
    lives = ref.get("lives") or {}
    ev_of: dict = defaultdict(set)          # kind -> its events' indices
    keyless: Counter = Counter()
    objs: dict = defaultdict(Counter)       # kind -> object -> its events
    by_cls: dict = defaultdict(lambda: defaultdict(set))
    times_: Counter = Counter()
    cnt: dict = defaultdict(Counter)        # kind -> class -> its explained events
    explained: set = set()
    every: set = set()
    for e in entries:
        i, _, c, k, o = e[:5]
        every.add(i)
        if k is None:
            continue
        ev_of[k].add(i)
        if o is None:
            keyless[k] += 1
            continue
        explained.add(i)
        objs[k][o] += 1
        by_cls[k][c].add(o)
        cnt[k][c] += 1
        if c in once:
            times_[(k, o, c)] += 1
    parts: Counter = Counter()
    bad: dict = {}
    life_kinds: dict = defaultdict(Counter)   # lifecycle -> kind -> its events
    for k in ev_of:
        n = len(ev_of[k])
        per = objs[k]
        kd = sum(per.values())
        for c, m in cnt[k].items():
            if c in lives:
                life_kinds[lives[c]][k] += m
        # (a kind holding a step of one of the search's lifecycles is judged by its births instead: a few
        # subscriptions living the whole record are few objects of many events, as a host is; a host's objects are
        # each born many times)
        life_ = any(c in lives or c in once for c in by_cls[k])
        if n and len(per) < 2 and not life_:
            parts["one object"] += n
            bad[k] = n
            continue
        if n >= 20 and len(per) >= RECORDS * min(n, kd):
            parts["records"] += n
            bad[k] = n
            continue
        if len(per) < FEW and kd >= COARSE_EVENTS * len(per) and not life_:
            parts["coarse key"] += n
            bad[k] = n
            continue
        b = float(keyless[k])
        parts["no key"] += keyless[k]
        if len(by_cls[k]) >= 2:
            a = _apart(by_cls[k], per)
            parts["join naming nothing"] += a
            b += a
        twice = sum(per[o] for o in per if any(times_[(k, o, c)] >= 2 for c in by_cls[k] if c in once))
        parts["born twice"] += twice
        b += twice
        life: Counter = Counter()
        for c, m in cnt[k].items():
            if c in lives:
                life[lives[c]] += m
        if len(life) >= 2:
            # (the events of the lifecycles other than the largest)
            m = sum(life.values()) - max(life.values())
            parts["lifecycles merged"] += m
            b += m
        bad[k] = min(n, b)
    # a lifecycle cut: one of the search's lifecycles split over kinds whose objects are one another's (its events
    # coded twice as new objects, never as one object's next step): the smaller pieces' events
    for lf, ks in life_kinds.items():
        if len(ks) < 2:
            continue
        top = max(ks, key=lambda k: (ks[k], str(k)))
        mine = set(objs[top])
        for k in ks:
            if k == top or not objs[k]:
                continue
            o = set(objs[k])
            if len(o & mine) / max(1, min(len(o), len(mine))) >= OVERLAP:
                cut = min(len(ev_of[k]) - bad.get(k, 0), ks[k])
                if cut > 0:
                    parts["lifecycle cut"] += cut
                    bad[k] = bad.get(k, 0) + cut
    unexplained = len(every - explained)
    parts["unexplained"] += unexplained
    return {"bad": bad, "parts": {w: round(v, 1) for w, v in parts.items() if v}, "unexplained": unexplained,
            "events": len(every), "by_kind": {k: len(v) for k, v in ev_of.items()}}


def judge(entries: list[tuple], prior_bits: float = 0.0, ref: dict | None = None, fields=None,
          most: int | None = MOST) -> dict:
    """The score every structure search climbs: one prequential code of every event together (``code``; a structure
    cut into kinds codes the same events with the same tables, so cutting is never cheaper by itself), each explained
    event's object named under ``KEY`` whatever fields its class names it by (a field a key in one class is coded as
    any value in another), an event about several objects coded once with its first; plus the prior; plus the blunt
    invariants (``blunt``) and the held-out prediction: a kind's events that break an invariant, or a kind that codes
    its fresh objects (first seen after the fit) no shorter than raw (it predicts nothing held out), are charged as
    unexplained (their bits under the kind replaced by their raw bits), so a structure that breaks one is never
    cheaper than leaving its events raw, and the prior makes it dearer.

    ``entries``: ``entry`` tuples. ``ref``: ``reference``'s (the search's own structure). Returns ``{bits, code,
    prior, penalty, blunt, unexplained, predict, parts, kinds, constraints, objects, events}``: ``bits`` the total
    (fewer is better), ``blunt`` the share of events unexplained or breaking an invariant (0 to 1), ``predict`` the
    bits an event saved over raw on fresh objects (the held-out prediction; None when none were seen). Linear in the
    entries (at most the newest ``most`` events)."""
    # (an event about several objects is coded once, under its most specific object: the kind whose objects have the
    # fewest events each, a request before its customer; the others are named by its values and coded free)
    per_obj: dict = defaultdict(lambda: [0, set()])
    for e in entries:
        if e[3] is not None and e[4] is not None:
            per_obj[e[3]][0] += 1
            per_obj[e[3]][1].add(e[4])
    fine = {k: n / max(1, len(os_)) for k, (n, os_) in per_obj.items()}
    entries = sorted(entries, key=lambda e: (e[1], e[0], e[4] is None, fine.get(e[3], math.inf), str(e[3]),
                                             str(e[4])))
    if most is not None:
        ix = []
        seen_i: set = set()
        for e in reversed(entries):
            if e[0] not in seen_i:
                seen_i.add(e[0])
                ix.append(e[0])
        if len(ix) > most:
            keep = set(ix[:most])
            entries = [e for e in entries if e[0] in keep]
    bl = blunt(entries, ref)
    if fields is None:
        # (the fields coded: the events' commonest, read from their own values, the same for every structure)
        have = Counter(f for e in entries[:: max(1, len(entries) // 2000)] for f in e[6])
        fields = [f for f, _ in have.most_common() if f not in SKIP and f != KEY][:FIELDS]
    fields = [f for f in fields if f != KEY]
    stream = []
    done: set = set()
    born: set = set()
    for i, t, c, k, o, st, vals, key in entries:
        if o is None:
            if i in done:
                continue
            # (an event no kind explains, or one its kind has no key for, is coded raw, once)
            done.add(i)
            stream.append((t, None, c, None, vals, k, (i, True)))
            continue
        ok = "/".join(map(str, o)) if isinstance(o, tuple) else str(o)
        if i in done:
            v, first = {KEY: ok}, False
        elif (k, o) not in born:
            # (a new object: its key fields coded as values, its id beside them free)
            v = dict(vals)
            v[KEY] = ok
            done.add(i)
            first = True
        else:
            # (a key field is left out once its object is named, only when its value is the object's id or a part of
            # it: a field called part of the key that the object does not hold is coded still)
            toks = {ok, *ok.split("/"), *(map(str, o) if isinstance(o, tuple) else ())}
            v = {p: x for p, x in vals.items() if p not in key or str(x) not in toks}
            v[KEY] = ok
            done.add(i)
            first = True
        born.add((k, o))
        stream.append((t, (k, o), c, st, v, k, (i, first)))
    fit = FIT
    got = code(stream, fields=fields + [KEY], detail=True)
    if not got["events"]:
        fit = 0.0
        got = code(stream, fields=fields + [KEY], fit=fit, detail=True)
    nul = _raw_null(entries, fields, fit)
    # each kind's scored events: their bits under it, and the same events' bits left raw (the null); the same of its
    # fresh objects (first seen after the fit: the held-out prediction)
    acc: dict = defaultdict(lambda: [0, 0.0, 0.0, 0, 0.0, 0.0])
    for (i, first), k, b, fresh in got.get("scored") or ():
        if k is None:
            continue
        a = acc[k]
        n0 = nul.get(i, 0.0) if first else 0.0
        a[0] += 1
        a[1] += b
        a[2] += n0
        if fresh and first:     # (an event about several objects is predicted with the one its values are coded with)
            a[3] += 1
            a[4] += b
            a[5] += n0
    # the broken constraints (born twice, moving after finished, merges; not "unborn": a merge hides births): their
    # objects' scored events, a share of each kind's
    broke: Counter = Counter()
    for (k, _), n in (got.get("broken") or {}).items():
        broke[k] += n
    penalty = 0.0
    kinds = {}
    predict_saved = predict_n = 0.0
    parts = dict(bl["parts"])
    for k, n in bl["by_kind"].items():
        s = acc.get(k) or [0, 0.0, 0.0, 0, 0.0, 0.0]
        share = bl["bad"].get(k, 0) / max(1, n)
        if s[0] and broke[k]:
            add = min(1.0 - share, broke[k] / s[0])
            parts["constraints broken"] = round(parts.get("constraints broken", 0) + add * n, 1)
            share += add
        pred = None
        if s[3]:
            pred = (s[5] - s[4]) / s[3]
            predict_saved += s[5] - s[4]
            predict_n += s[3]
            if s[3] >= PREDICT_EVENTS and pred <= 0 and share < 1.0:
                parts["predicts nothing held out"] = round(parts.get("predicts nothing held out", 0)
                                                           + n * (1 - share), 1)
                share = 1.0
        if s[0]:
            penalty += share * (max(0.0, s[2] - s[1]) + BAD * s[0])
        kinds[k] = {"events": n, "bad": round(share, 4), "predict": None if pred is None else round(pred, 3)}
    N = max(1, bl["events"])
    bad_events = bl["unexplained"] + sum(v["bad"] * v["events"] for v in kinds.values())
    return {"bits": round(prior_bits + got["bits"] + penalty, 3), "code": round(got["bits"], 3),
            "prior": round(prior_bits, 3), "penalty": round(penalty, 3),
            "null": round(sum(nul.values()), 3),
            "blunt": round(min(1.0, bad_events / N), 6), "unexplained": round(bl["unexplained"] / N, 6),
            "predict": round(predict_saved / predict_n, 3) if predict_n else None,
            "parts": {w: v for w, v in parts.items() if v}, "kinds": kinds,
            "constraints": got.get("constraints") or {}, "objects": got.get("objects", 0), "events": bl["events"],
            "scored": len({i for (i, _), _, _, _ in got.get("scored") or ()})}   # (events, not entries: an event
    # about several objects is one event)


_NULLS: dict = {}          # the null of a set of events (each scored event's bits left raw), by the events and fields


def _raw_null(entries: list[tuple], fields: list, fit: float) -> dict:
    """Each scored event's bits with every event left raw (no object: the null, the same for every structure judged
    on these events, so it is kept: a search judges hundreds of structures on one sample)."""
    one: dict = {}
    for e in entries:
        one.setdefault(e[0], e)
    key = (len(one), hash(tuple((i, e[1], e[2]) for i, e in one.items())), tuple(fields), fit)
    got = _NULLS.get(key)
    if got is None:
        r = code([(e[1], None, e[2], None, e[6], None, (i, True)) for i, e in one.items()], fields=fields, fit=fit,
                 detail=True)
        got = {i: b for (i, _), _, b, _ in r.get("scored") or ()}
        if len(_NULLS) >= 8:
            _NULLS.pop(next(iter(_NULLS)))
        _NULLS[key] = got
    return got


# ---- evidence of object-ness (step 5b): what an object's id has that a random field of the same values does not

PERMS = 3                  # shuffles of the events' objects the evidence is measured against (the null: a field whose
                           # values fall on the events at random, each value on as many events as the object's id)
EVIDENCE_EVENTS = 4000     # events read at most (whole objects, chosen by a hash of their id: never a cut lifecycle)
STAB_WINDOWS = 4           # windows of time the evidence is measured on again (stability)


def _h(x) -> int:
    """A hash of a value that is the same in every process (Python's own is salted)."""
    import zlib
    return zlib.crc32(str(x).encode())


def _terms(ts: list, kinds: list, vals: list, lab: list, fields: list, span: float, t0: float) -> dict:
    """The object-ness statistics of one grouping of events (``lab[i]``: event i's object): how short the lives of
    objects of two events or more are (``life``: minus the mean log2 of a life over the read's span), how well an
    object's kind of event says its next (``order``: minus the conditional entropy of the next kind given the last,
    a start and an end marker included), the share of objects (away from the read's start) born in a kind that starts
    objects and never moving on from one that ends them (``cons``), and per field the share of objects of two values
    or more holding one value (``fd``)."""
    objs: dict = {}
    for i, o in enumerate(lab):
        objs.setdefault(o, []).append(i)
    g = span / 1000.0 + 1e-9
    lives = [math.log2((ts[ix[-1]] - ts[ix[0]] + g) / (span + g)) for ix in objs.values() if len(ix) >= 2]
    tr: Counter = Counter()
    cur: Counter = Counter()
    first: Counter = Counter()
    for ix in objs.values():
        prev = "\x00start"
        for i in ix:
            tr[(prev, kinds[i])] += 1
            cur[prev] += 1
            prev = kinds[i]
        tr[(prev, "\x00end")] += 1
        cur[prev] += 1
        first[kinds[ix[0]]] += 1
    tot = sum(tr.values())
    h = -sum(k / tot * math.log2(k / cur[a]) for (a, _), k in tr.items()) if tot else 0.0
    # conservation: born where objects start (a kind first in half as many of them as the commonest first kind, or
    # more), never moving on after a kind that ends them (nine in ten of its events an object's last, three at least)
    occ: Counter = Counter(kinds[i] for ix in objs.values() for i in ix)
    last: Counter = Counter(kinds[ix[-1]] for ix in objs.values())
    top = max(first.values())
    starts = {k for k, n in first.items() if n >= 0.5 * top}
    ends = {k for k, n in last.items() if n >= 3 and n >= 0.9 * occ[k]}
    edge = t0 + 0.02 * span
    ok = n_ = 0
    for ix in objs.values():
        if ts[ix[0]] < edge:
            continue
        n_ += 1
        ok += kinds[ix[0]] in starts and not any(kinds[i] in ends for i in ix[:-1])
    fd = {}
    for f in fields:
        same = held = 0
        for ix in objs.values():
            v0 = None
            n_v = 0
            diff = False
            for i in ix:
                v = vals[i].get(f)
                if v is None:
                    continue
                n_v += 1
                if v0 is None:
                    v0 = v
                elif v != v0:
                    diff = True
                    break
            if n_v >= 2:
                held += 1
                same += not diff
        if held >= 3:
            fd[f] = same / held
    return {"life": -sum(lives) / len(lives) if lives else 0.0, "order": -h, "cons": ok / n_ if n_ else 1.0,
            "fd": fd, "objects": len(objs), "multi": len(lives)}


def _null(ts, kinds, vals, lab, fields, span, t0, perms: int, seed: int) -> list:
    import random
    rng = random.Random(seed)
    out = []
    for _ in range(perms):
        sh = list(lab)
        rng.shuffle(sh)
        out.append(_terms(ts, kinds, vals, sh, fields, span, t0))
    return out


def _gain(real: dict, nulls: list) -> dict:
    """Each statistic against its mean over the shuffles: positive is evidence of objects."""
    k = max(1, len(nulls))
    fd = 0.0
    for f, r in real["fd"].items():
        b = sum(n["fd"].get(f, 0.0) for n in nulls) / k
        fd += max(0.0, r - b) if r >= 0.9 else 0.0       # (an attribute: constant in nine objects of ten or more)
    return {"life": real["life"] - sum(n["life"] for n in nulls) / k,
            "order": real["order"] - sum(n["order"] for n in nulls) / k,
            "cons": real["cons"] - sum(n["cons"] for n in nulls) / k,
            "fd": fd}


# The weight of each term in the log-odds (natural log) that a candidate is a real kind of object, fitted by logistic
# regression on the benchmark's tuning candidates (research/materialization-inference/bench: seeds 101, 103, 104, 105 and
# aws-sim 6 to 9, every candidate the validator held, labelled a true kind when half its events or more are one true
# type's; never the held-out suite). Each term's weight times its value is its log Bayes factor of "an object" against
# "not an object" (a naive-Bayes reading of the logistic fit); their sum, with the prior odds (``bias``), is the
# posterior log-odds, so the confidence is calibrated where the fit is (checked on held-out: see the commit and SPEC).
WEIGHTS = {"bias": -1.3117, "life": 1.871, "order": 4.33, "cons": 0.0, "fd": 4.655, "stab": 0.872, "per": 0.071,
           "saved": -0.896, "lobj": 3.565}


def features(ev: dict, saved: float | None) -> dict | None:
    """The terms of the object-ness log-odds, each bounded (a term past its bound says nothing more): the evidence
    (``evidence``) and the prediction (bits saved an event over leaving the events unexplained, held out)."""
    if not ev or "life" not in ev:
        return None
    return {"life": max(-2.0, min(6.0, ev["life"])), "order": max(-1.0, min(3.0, ev["order"])), "cons": ev["cons"],
            "fd": min(4.0, ev["fd"]), "stab": ev["stab"] if ev.get("stab") is not None else 0.5,
            "per": min(6.0, ev["per"]), "saved": max(-4.0, min(8.0, saved if saved is not None else 0.0)),
            "lobj": math.log2(1 + ev["objects"]) / 10}


def objectness(ev: dict, saved: float | None, weights: dict | None = None) -> dict | None:
    """One comparable quantity: the log-odds (in bits) that the candidate's objects are real objects, its evidence
    against chance and its prediction held out together, each term's share (its log Bayes factor, in bits) and the
    confidence (the probability the log-odds says)."""
    x = features(ev, saved)
    if x is None:
        return None
    w = weights or WEIGHTS
    parts = {k: w.get(k, 0.0) * v / math.log(2) for k, v in x.items()}
    z = w.get("bias", 0.0) / math.log(2) + sum(parts.values())
    return {"bits": round(z, 3), "confidence": round(1 / (1 + 2.0 ** -max(-60.0, min(60.0, z))), 4),
            "parts": {k: round(v, 3) for k, v in parts.items()}}


def evidence(stream: list[tuple], key_fields=(), fields=None, perms: int = PERMS) -> dict:
    """Evidence that the candidate's objects are objects, each statistic against the same events' objects shuffled
    (``_terms``, ``_gain``): ``life`` (doublings shorter than chance an object of two events or more lives: a bounded
    lifetime), ``order`` (bits an object's last kind of event says of its next beyond chance: several kinds of event in
    a consistent order), ``cons`` (born = finished + in progress: the share of objects born in a start, never moving on
    after an end, beyond chance), ``fd`` (attributes the id determines: per field constant within nine objects of ten,
    its share beyond chance, summed), ``stab`` (the share of ``STAB_WINDOWS`` windows of time, of five objects of two
    events at least, whose own evidence is positive: the same fit on consecutive windows), ``per`` (log2 of events an
    object) and ``objects``. ``stream`` as ``code`` reads it; events with no object are left out."""
    ev = sorted((x for x in stream if x[1] is not None), key=lambda x: (x[0], str(x[1]), str(x[2])))
    objs = {x[1] for x in ev}
    if len(ev) > EVIDENCE_EVENTS:            # whole objects, by a hash of their ids, until the events are enough
        keep = set(sorted(objs, key=lambda o: (_h(o), str(o)))[: max(3, int(len(objs) * EVIDENCE_EVENTS / len(ev)))])
        ev = [x for x in ev if x[1] in keep]
        objs = keep
    if len(ev) < 8 or len(objs) < 3:
        return {"objects": len(objs), "events": len(ev)}
    ts = [x[0] for x in ev]
    kinds = [x[2] for x in ev]
    vals = [x[4] for x in ev]
    lab = [x[1] for x in ev]
    if fields is None:
        have = Counter(f for v in vals[:: max(1, len(vals) // 1000)] for f in v)
        fields = [f for f, _ in sorted(have.items(), key=lambda x: (-x[1], x[0])) if f not in SKIP][:FIELDS]
    fields = [f for f in fields if f not in SKIP and f not in set(key_fields)]
    t0, span = ts[0], max(1e-9, ts[-1] - ts[0])
    seed = len(ev) * 7919 + len(objs)
    real = _terms(ts, kinds, vals, lab, fields, span, t0)
    g = _gain(real, _null(ts, kinds, vals, lab, fields, span, t0, perms, seed))
    # stability: the same evidence on each window of time alone (one shuffle each)
    pos = n_w = 0
    for w in range(STAB_WINDOWS):
        a, b = t0 + w * span / STAB_WINDOWS, t0 + (w + 1) * span / STAB_WINDOWS
        ix = [i for i, t in enumerate(ts) if a <= t < b or (w == STAB_WINDOWS - 1 and t == b)]
        sub = [lab[i] for i in ix]
        if sum(1 for k in Counter(sub).values() if k >= 2) < 5:
            continue
        sts, sk, sv = [ts[i] for i in ix], [kinds[i] for i in ix], [vals[i] for i in ix]
        sspan = max(1e-9, sts[-1] - sts[0])
        r = _terms(sts, sk, sv, sub, fields, sspan, sts[0])
        gw = _gain(r, _null(sts, sk, sv, sub, fields, sspan, sts[0], 1, seed + w + 1))
        n_w += 1
        pos += (gw["life"] + gw["order"] + gw["cons"] + gw["fd"]) > 0.05
    return {**{k: round(v, 4) for k, v in g.items()}, "stab": round(pos / n_w, 3) if n_w else None,
            "per": round(math.log2(len(ev) / len(objs)), 4), "objects": len(objs), "events": len(ev),
            "multi": real["multi"]}
