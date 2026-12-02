"""Keys of objects by a level-wise search over combinations of fields (HyUCC/TANE-style; modelling2 step 3,
docs/proposals/modelling2-inference.md §2): one field, then pairs, then triples, at most ``MOST`` fields together.

A class's events are about objects; an object may be named by one field or by several together (a ticket by its org
and its number, when numbers restart in each org; a job by its region, cluster and sequence). The search runs over
the class's fields and every combination of them, judged on the events of its *unit*: the events of the class's
source whose kinds of event all carry the combination's fields (one object's events are often of several kinds, and a
kind of event that happens once in a life, a ticket opened, holds each object once). Nothing is decided by a field's
name: only by its values.

**Pruning** (each from the values):
- *Profiles*: a field is never a key part when it is a constant, one value per event (an event's own id), a list,
  text (keyable() refuses words with spaces), a reading (floats are never keyable), or names other events.
- *Minimality*: a combination is tried only when every smaller part of it one field fewer is *too coarse* (its groups
  hold several objects: a signal of state comes back in half its groups or more, as each object passes through its
  states once; the signal is the kind of event, or, when the unit's events are all of one kind, each word field of
  it), and never when a part of it is already a key.
- *Dependency*: a combination that groups the events no finer than a part of it (its added field fixed by the
  others) is the part again, and is not tried further.
- *Per event*: a combination whose groups hold under 1.5 events each names events, not objects; nor are its supersets
  tried.
- *States*: a part of a dozen values or fewer whose values follow one another in time within the rest's groups, the
  rest fixing the object's attributes (a pod's phase), is a state, never a key's part.

**What makes a combination a key of objects, not of events** (``evaluate`` and ``search``), on the unit's events
grouped by it: a signal that came back in its parts' groups comes back in under half of its own, half as often or
less, and half as often as when each part's values are shuffled within the rest's groups (the same groups split at
random: a field drawn at random for each event, a host, only makes smaller parts); several events a group (no pass
when every group has one); the kinds of event in a consistent order within the groups (an object is born, changes,
finishes: the order of each pair of kinds agrees across the groups), or another field functionally determined
(approximately: the g3 measure, the share of rows agreeing with their group's commonest value), each against the same
statistic on the groups drawn at random (the combination's values shuffled over the events, seeded), as a z score,
significant once the p values of every combination tried in one search are corrected together (Benjamini-Hochberg,
``FDR``) and at least ``GAIN`` of the way from chance to perfect; the groups' lives bounded (the median life of those
seen whole, not cut by the record read's edges, under half the span).

**The pick** among the keys found is the simplest first (the fewest fields: minimality), then by the strength of the
evidence (its gain over chance), then the one whose parts tell more objects apart (two keys as strong, one fixing the
other's extra part), then by how many events they cover; never by the cardinality alone.

Standard library only. ``search`` is called by ``infer.subject`` for each class."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from itertools import combinations

MOST = 4                 # fields in a key at most
PARTS = 8                # candidate parts a class at most (the combinations of 8, at most 4: 162)
FDR = 0.01               # the false discovery rate of the keys found in one search
SHUFFLES = 4             # the chance baselines drawn for each statistic
COARSE = 0.5             # the share of groups in which the kinds of event come back: several objects a group
PER_EVENT = 1.5          # events a group at least, on average, for the groups to be objects
GAIN = 0.5               # the evidence's gain over chance a key needs, beyond being significant: half the way from
                         # chance to a perfect order (a field drawn at random cuts objects into parts still ordered a
                         # little better than chance)


class Unit:
    """The events of one source, by class, and the fields each class carries (in 90% of its events or more)."""

    def __init__(self, rows: list[dict], times: list[float], cls: dict, cls_of_row: list, token=None):
        self.rows, self.times, self.cls_of_row = rows, times, cls_of_row
        self.by_src: dict = defaultdict(list)
        self.fields: dict = {}
        self.tokens: dict = {}           # class -> its word fields of 2 to 12 values (a state carried in a field)
        for c, ix in cls.items():
            if not ix:
                continue
            have = Counter(p for i in ix for p in rows[i])
            self.fields[c] = {p for p, k in have.items() if k >= 0.9 * len(ix)}
            self.by_src[str(rows[ix[0]].get("source"))].append((c, ix))
            if token is not None:
                some = ix[:: max(1, len(ix) // 300)]
                self.tokens[c] = sorted(p for p in self.fields[c] if p not in ("source", "type") and "[" not in p
                                        and 2 <= len({str(rows[i].get(p)) for i in some}) <= 12
                                        and all(token(rows[i].get(p)) for i in some if rows[i].get(p) is not None))
        self.cache: dict = {}

    def of(self, src: str, combo: tuple) -> list[int]:
        """The events of the source's classes that carry every field of ``combo``, in time order."""
        got = [i for c, ix in self.by_src.get(src, ()) if set(combo) <= self.fields.get(c, set()) for i in ix]
        return sorted(got, key=lambda i: (self.times[i], i))


def _scalar(v):
    if isinstance(v, tuple):
        return v[0] if len(set(v)) == 1 else None
    return v


def _val(row, combo):
    return tuple(str(_scalar(row.get(p))) for p in combo)


def parts(rows, idx, event_ids: set, keyable, fingerprint) -> list[str]:
    """The class's fields that could be part of a key, from their values: carried by 90% of its events, never a list,
    scalar and keyable (no text, no float, no time), not a constant, not one value an event (its own id), not values
    naming other events, not true/false. The ``PARTS`` with the most values (a part with few values is tried with
    others; the commonest few-valued fields beyond them are scope, which an id refines)."""
    n = len(idx)
    have = Counter(p for i in idx for p in rows[i])
    out = []
    for p, k in have.items():
        if k < 0.9 * n or p in ("source", "type", "id", "causedby") or "[" in p:
            continue
        vals = [_scalar(rows[i].get(p)) for i in idx]
        if any(v is not None and not keyable(v) for v in vals):
            continue
        vs = [str(v) for v in vals if v is not None]
        if len(vs) < 0.9 * n:
            continue
        d = set(vs)
        if len(d) <= 1 or d <= {"true", "false"} or len(d) >= 0.98 * len(vs):
            continue
        if event_ids and sum(1 for v in d if v in event_ids) >= 0.5 * len(d):
            continue
        out.append((-len(d), fingerprint(d), p))
    return [p for _, _, p in sorted(out)[:PARTS]]


def _returns(seq) -> bool:
    """A value of seq comes back after another (an object passes through each kind of its life once in a row)."""
    seen, last = set(), object()
    for v in seq:
        if v != last:
            if v in seen:
                return True
            seen.add(v)
            last = v
    return False


def _order(groups, label) -> tuple[float, int]:
    """How consistently the kinds of event are ordered within the groups: over the pairs of kinds met in one group,
    the share of the groups agreeing with the commoner order of the pair (1: always the same order); and how many
    such pairs there were."""
    pair = Counter()
    for g in groups:
        first = {}
        for k, i in enumerate(g):
            first.setdefault(label[i], k)
        ks = sorted(first, key=first.get)
        for a, b in combinations(ks, 2):
            pair[(a, b)] += 1
    tot = agree = 0
    seen = set()
    for (a, b), n in pair.items():
        if (a, b) in seen:
            continue
        m = pair.get((b, a), 0)
        seen |= {(a, b), (b, a)}
        tot += n + m
        agree += max(n, m)
    return (agree / tot if tot else 0.0), tot


def _state_part(u: Unit, src: str, combo: tuple, p: str) -> bool:
    """Part ``p`` of the combination is a state, not a key's part: a field of a dozen values or fewer whose values, in
    the groups of the rest of the combination, follow one another in time (each value's events after the last of the
    one before, in 80% of the groups: a pod's phase, pending, then running). A scope field, a region, splits a group
    into objects that live at once."""
    k = ("state", src, combo, p)
    if k in u.cache:
        return u.cache[k]
    rest = tuple(x for x in combo if x != p)
    got = False
    ix = u.of(src, combo)
    rows, times = u.rows, u.times
    val = {i: str(rows[i].get(p)) for i in ix}
    if len(set(val.values())) <= 12:            # (a few values: a word, a step number)
        spans: dict = defaultdict(dict)
        for i in ix:
            g, v = _val(rows[i], rest), val[i]
            a = spans[g].get(v)
            spans[g][v] = (times[i], times[i]) if a is None else (a[0], times[i])
        multi = [sorted(vs.values()) for vs in spans.values() if len(vs) >= 2]
        if len(multi) >= 5:
            seq = sum(1 for vs in multi if all(b[0] >= a[1] for a, b in zip(vs, vs[1:]))) / len(multi)
            got = seq >= 0.8 and _one_object(rows, ix, combo, rest)
    u.cache[k] = got
    return got


def _split_by_chance(u: Unit, src: str, combo: tuple, p: str, sig: str) -> float:
    """The returns of signal ``sig`` (``""``: the kind of event) in the combination's groups when part ``p``'s values
    are shuffled within the groups of the rest of it: the same groups split at random into parts of the same sizes. A
    part that names objects takes the returns out far better than such a split; a field drawn at random for each event
    (a host) does no better, its parts being merely smaller."""
    k = ("split", src, combo, p, sig)
    if k in u.cache:
        return u.cache[k]
    rows, label = u.rows, u.cls_of_row
    ix = u.of(src, combo)
    rest = tuple(x for x in combo if x != p)
    by = defaultdict(list)
    for i in ix:
        by[_val(rows[i], rest)].append(i)
    rng = random.Random(len(ix) * 131 + len(by))
    seq = (lambda i: label[i]) if not sig else (lambda i: str(rows[i].get(sig)))
    got = []
    for _ in range(2):
        groups = defaultdict(list)
        for g, its in by.items():
            vs = [str(_scalar(rows[i].get(p))) for i in its]
            rng.shuffle(vs)
            for i, v in zip(its, vs):
                groups[(g, v)].append(i)
        multi = [g for g in groups.values() if len(g) >= 2]
        got.append(sum(1 for g in multi if _returns([seq(i) for i in g])) / len(multi) if multi else 0.0)
    u.cache[k] = sum(got) / len(got)
    return u.cache[k]


def _one_object(rows, ix, combo, rest) -> bool:
    """The groups of ``rest`` are each one object across the values of the combination's other part: some field of
    most of the events, not in the combination and of more than one value, is fixed both by the combination and by
    ``rest`` alone (an attribute of the object, the same before and after its state changed). Objects that only follow
    one another (jobs of one sequence number in each cluster) have attributes of their own."""
    n = len(ix)
    have = Counter(f for i in ix[:: max(1, n // 300)] for f in rows[i])
    m = len(ix[:: max(1, n // 300)])
    for f, c in have.items():
        if f in combo or f in ("source", "type", "id", "causedby", "item") or c < 0.5 * m:
            continue
        if len({str(rows[i].get(f)) for i in ix}) < 2:
            continue
        ok = True
        for key in (combo, rest):
            by = defaultdict(Counter)
            for i in ix:
                if rows[i].get(f) is not None:
                    by[_val(rows[i], key)][str(rows[i].get(f))] += 1
            tot = sum(sum(c_.values()) for c_ in by.values() if sum(c_.values()) >= 2)
            agree = sum(c_.most_common(1)[0][1] for c_ in by.values() if sum(c_.values()) >= 2)
            if not tot or agree < 0.95 * tot:
                ok = False
                break
        if ok:
            return True
    return False


def _fd(groups, rows, f) -> tuple[float, int]:
    """g3 of key -> f over the groups of two rows or more holding f: the share of their rows agreeing with their
    group's commonest value."""
    tot = agree = 0
    for g in groups:
        vs = [str(rows[i].get(f)) for i in g if rows[i].get(f) is not None]
        if len(vs) >= 2:
            tot += len(vs)
            agree += Counter(vs).most_common(1)[0][1]
    return (agree / tot if tot else 0.0), tot


def _z(x: float, null: list[float]) -> float:
    m = sum(null) / len(null)
    sd = math.sqrt(sum((y - m) ** 2 for y in null) / max(1, len(null) - 1))
    return (x - m) / max(sd, 1e-3, 0.02 * (1 - m))


def _p(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


def evaluate(u: Unit, src: str, combo: tuple, span: float, window, margin) -> dict:
    """The combination judged as a key of objects on its unit's events (cached by source and combination)."""
    k = (src, combo)
    if k in u.cache:
        return u.cache[k]
    rows, times, label = u.rows, u.times, u.cls_of_row
    ix = u.of(src, combo)
    groups = defaultdict(list)
    for i in ix:
        groups[_val(rows[i], combo)].append(i)
    n, ng = len(ix), len(groups)
    multi = [g for g in groups.values() if len(g) >= 2]
    out = {"combo": combo, "rows": n, "groups": ng, "multi": sum(len(g) for g in multi) / max(1, n),
           "per_event": n < PER_EVENT * max(1, ng) or not multi, "kinds": len({label[i] for i in ix})}
    if out["per_event"]:
        out.update(coarse=0.0, p=1.0, gain=0.0, returns={}, life=None)
        u.cache[k] = out
        return out
    # the returns of each signal of an object's state: the kind of event; and, when the unit's events are all of one
    # kind, each word field of it that is not part of the combination (a state carried in a field)
    kinds = {label[i] for i in ix}
    sigs = [None] if len(kinds) > 1 else [t for t in u.tokens.get(next(iter(kinds)), ()) if t not in combo]
    out["returns"] = {}
    for t in sigs:
        seq = (lambda i: label[i]) if t is None else (lambda i, t=t: str(rows[i].get(t)))
        out["returns"][t or ""] = sum(1 for g in multi if _returns([seq(i) for i in g])) / len(multi)
    out["coarse"] = max(out["returns"].values(), default=0.0)
    # the chance baselines: the combination's values shuffled over the same events (seeded: the same decision every
    # time it is made on the same events)
    rng = random.Random(n * 7919 + ng)
    keys = [_val(rows[i], combo) for i in ix]
    nulls = []
    for _ in range(SHUFFLES):
        rng.shuffle(keys)
        g2 = defaultdict(list)
        for key, i in zip(keys, ix):
            g2[key].append(i)
        nulls.append([g for g in g2.values() if len(g) >= 2])
    best = (0.0, 1.0, None)                       # (gain over chance, p, what)
    order, pairs = _order(multi, label)
    if pairs >= 10:
        null = [_order(g, label)[0] for g in nulls]
        z = _z(order, null)
        m = sum(null) / len(null)
        best = max(best, ((order - m) / max(1e-9, 1 - m), _p(z), "order"), key=lambda x: (-x[1], x[0]))
    # the other fields fixed by the combination: an object's attributes (a field of the unit, not of the combination,
    # not one value an event, with few enough values to be shared)
    have = Counter(p for i in ix[:: max(1, n // 400)] for p in rows[i])
    probes = []
    for f, c in have.items():
        if f in combo or f in ("source", "type", "id", "causedby", "item") or c < 2:
            continue
        vals = {str(rows[i].get(f)) for i in ix[:: max(1, n // 400)] if rows[i].get(f) is not None}
        if 2 <= len(vals) <= max(2, 0.5 * ng):
            probes.append(f)
    for f in sorted(probes)[:12]:
        d, tot = _fd(multi, rows, f)
        if tot < 10:
            continue
        null = [_fd(g, rows, f)[0] for g in nulls]
        m = sum(null) / len(null)
        if d < 0.9:
            continue
        cand = ((d - m) / max(1e-9, 1 - m), _p(_z(d, null)), f"determines {f}")
        if (cand[1], -cand[0]) < (best[1], -best[0]):
            best = cand
    out["gain"], out["p"], out["evidence"] = round(best[0], 4), best[1], best[2]
    # lives: the groups seen whole (not within a typical gap of the record read's edges) live a bounded time
    lo, hi = window
    gaps = [times[b] - times[a] for g in multi for a, b in zip(g, g[1:])]
    mg = margin(gaps)
    whole = sorted((times[g[-1]] - times[g[0]]) / span for g in multi
                   if times[g[0]] - lo >= mg and hi - times[g[-1]] >= mg) if span > 0 else []
    out["life"] = whole[len(whole) // 2] if whole else None
    u.cache[k] = out
    return out


def search(u: Unit, src: str, idx: list, span: float, window, margin, keyable, fingerprint, event_ids: set) -> dict:
    """The keys of the class's objects, level by level: ``{"levels": [[evaluation, ...], ...], "keys": [evaluation, ...]
    (the keys found, minimal, significant after the correction), "key": the pick or None, "coarse": the single fields
    too coarse}``. A single field that is not too coarse is never extended (a combination holding a key is not
    minimal)."""
    ps = parts(u.rows, idx, event_ids, keyable, fingerprint)
    levels = []
    tried = []
    extend = set()                                  # combinations too coarse, to be refined
    found: list[tuple] = []
    one = [evaluate(u, src, (p,), span, window, margin) for p in ps]
    levels.append(one)
    for e in one:
        if not e["per_event"] and e["coarse"] >= COARSE:
            extend.add(e["combo"])
    prev = {e["combo"]: e for e in one}
    for size in range(2, MOST + 1):
        cands = set()
        for a in extend:
            if len(a) != size - 1:
                continue
            for p in ps:
                if p in a:
                    continue
                c = tuple(sorted(a + (p,), key=ps.index))
                if c in cands or any(set(f) <= set(c) for f in found):
                    continue
                # every part of one field fewer is too coarse (TANE's apriori step), none is a key
                if all(tuple(x for x in c if x != y) in extend for y in c):
                    cands.add(c)
        level = []
        for c in sorted(cands, key=lambda c: [ps.index(x) for x in c]):
            e = evaluate(u, src, c, span, window, margin)
            sub = [prev.get(tuple(x for x in c if x != y)) for y in c]
            if e["per_event"]:
                continue
            if any(s is not None and s["groups"] >= e["groups"] for s in sub):
                continue                            # no finer than a part of it: its added field is fixed by the rest
            level.append(e)
            # it names objects where its parts held several: a signal of state that came back in its parts' groups
            # comes back in under half of its own, and in half as many or fewer
            drops = [t for t, r in e["returns"].items()
                     if r < COARSE and any(s is not None and s["returns"].get(t, 0.0) >= COARSE and r <= 0.5 * s["returns"][t]
                                           for s in sub)]
            state = next((p for p in c if _state_part(u, src, c, p)), None)
            if state is not None:
                e["why"] = f"{state} changes within its objects in order: a state, not a key's part"
                continue
            # and better than the same groups split at random by each part (shuffled within the rest's groups)
            drops = [t for t in drops if all(e["returns"][t] <= 0.5 * _split_by_chance(u, src, c, p, t) for p in c)]
            if not drops:
                if e["coarse"] >= COARSE:
                    e["why"] = "its groups hold several objects (their states come back in them)"
                    extend.add(c)
                else:
                    e["why"] = "it does not take the returns out of its parts' groups"
                continue
            tried.append(e)
        levels.append(level)
        prev.update({e["combo"]: e for e in level})
        # the keys of this level: significant over every combination tried so far (Benjamini-Hochberg)
        ok = _bh([e for e in tried], FDR)
        new = []
        for e in level:
            if e not in tried:
                continue
            if id(e) not in ok:
                e["why"] = f"its groups are no more objects than chance makes (p {e['p']:.2g})"
            elif e["gain"] < GAIN:
                e["why"] = (f"its groups are only a little more objects than chance makes (gain {e['gain']:.2f}): "
                            f"a field that splits objects at random")
            elif e["multi"] < 0.5:
                e["why"] = "most of its groups hold one event"
            elif e["life"] is not None and e["life"] > 0.5:
                e["why"] = f"its groups live as long as the record ({e['life']:.2f} of it)"
            else:
                e["why"] = (f"its groups are objects: {e['evidence']} beyond chance (gain {e['gain']:.2f}, "
                            f"p {e['p']:.2g})")
                new.append(e)
        if new:
            found += [e["combo"] for e in new]
            break                                   # the simplest keys found: no larger one is needed
        if not any(len(a) == size for a in extend):
            break
    keys = [e for lv in levels for e in lv if e["combo"] in found]
    # the simplest, then the strongest evidence, then (two keys as strong: one fixes the other's extra part) the one
    # whose parts tell more objects apart, then the more events covered
    card = {e["combo"][0]: e["groups"] for e in one}
    keys.sort(key=lambda e: (len(e["combo"]), -round(e["gain"], 2),
                             -sum(math.log(max(2, card.get(x, 2))) for x in e["combo"]), -e["rows"],
                             [fingerprint([x]) for x in e["combo"]]))
    return {"levels": levels, "keys": keys, "key": keys[0] if keys else None, "parts": ps,
            "coarse": sorted(c[0] for c in extend if len(c) == 1)}


def _bh(es: list, q: float) -> set:
    """The evaluations kept at false discovery rate q (Benjamini-Hochberg over their p values)."""
    if not es:
        return set()
    ranked = sorted(es, key=lambda e: e["p"])
    m = len(ranked)
    cut = 0
    for k, e in enumerate(ranked, 1):
        if e["p"] <= q * k / m:
            cut = k
    return {id(e) for e in ranked[:cut]}
