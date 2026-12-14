"""Joins as inclusion dependencies (modelling2 step 4, docs/proposals/modelling2-inference.md §2): which classes of
event are about one kind of object, which name another kind's objects (a relation), and which events are about objects
of several kinds at once (overlap: an assignment about an order, its courier and its vehicle; a transfer about two
accounts). Decided from the values alone, never from what a field or a type is called.

**The test.** A value set ``A`` is *contained* in ``B`` (an inclusion dependency, ``A ⊆ B``) when the values they share
are more than two random sets of their sizes would share, drawn from the values the sample holds of that kind (the
universe: every keyable text value, or every number of the domain, or every combination for a key of several fields):
the hypergeometric upper tail, corrected for every pair tested together (Benjamini-Hochberg at ``Q``), and when most
of ``A``'s values are ``B``'s (the effect, ``FLOOR``: a dependency that holds for most values, not a coincidence of a
few). Pairs are found from a coordinated sample of each side's values (``SKETCH`` values of smallest hash: two sets
sharing values share some of their smallest), and each pair found is then counted exactly on the sample.

**Object types** (``object_types``), as OCEL's object-type identification: each class's key values (its subject's) are
a key domain. Classes whose key domains contain each other (both ways) are one kind of object; so are the classes of
one lifecycle the record read cuts (``infer.lifecycle_kin``: one source, keyed by one domain, of one shape, sharing
values beyond chance), and a class of one source and type split by a discriminator, keyed by the same field, whose
fields are one's within the other's (an alert per alert name). A group contained one way only in another is either a
step of the other's objects (one kind of event, a flag done of the flags created: merged) or another kind of object
named by the other's ids (several kinds of event of its own, in a life of their own: a rollout named by the CI run
that built it, which comes after the run has finished): a *relation*, drafted as a link, never a merge. Distinct
objects numbered from one sequence (issues and pull requests) share no values and are never joined; those sharing ids
both ways (a run and its rollout, every run rolled out) are put apart after by their own lifecycles (modelling2's
split).

**References and overlap** (``references``): a field of a class, not its key, whose values are contained in another
kind of object's key domain names those objects (never a second name of the event's own object, nor a value most kinds
of event of several sources carry: a host). The class's events are *about* them too (one event in several
materializations) when they are other objects of its own kind, each named by several of its objects (a transfer's other
account; never a chain, a version's previous one), or when each of them takes part in one of the class's objects at
a time, several in turn (a courier delivers one order, then the next): the objects of the class naming one value
follow one another in time, beyond what the same objects given the values at random do (corrected for every field
tested, and half the way from that to always). Otherwise the field is a link: a part of the class's own key (a step's
run: a child named under its parent, 1:N), an object named by one object only (a node's instance, a pod's address:
1:1), many at once (pods on a node), or named by a one-event object (a person created in an organization).

Standard library only."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict

Q = 0.01                   # the false discovery rate over every dependency tested in one search
FLOOR = 0.5                # the effect a dependency needs beyond chance: most of the contained side's values
GAIN = 0.5                 # how far from chance to always the objects naming one value must follow one another
SKETCH = 64                # values of smallest hash a side is paired by
SHUFFLES = 8               # the chance baselines of the order test
SPACE = "\x1d"
SIBLINGS_ANY = True       # siblings joined whatever else their groups hold (a watch's pods not yet running, joined
#                            with the scheduler's events naming them, and the running ones, with their metrics: one kind
#                            of object); off: only groups of nothing but siblings
OVERRIDE: dict = {}        # (a, b) -> kept, whatever the test says (empty in modelling2; the relaxed searches' rounded joins)
ENVELOPE_OTHERS = True     # the envelope (a field naming everything) counted among the others' kinds only: its own kinds
#                            naming their own objects are no envelope (insight wave2-1)
MEMBER_LINKS = True        # a member's field naming another kind's objects is a relation too (insight wave2-1)


def _lc(a: int, b: int) -> float:
    return math.lgamma(a + 1) - math.lgamma(b + 1) - math.lgamma(a - b + 1)


def tail(x: int, U: int, K: int, n: int) -> float:
    """P(X >= x) for X the values two random sets of sizes ``n`` and ``K`` drawn from ``U`` share (hypergeometric)."""
    if x <= 0:
        return 1.0
    U = max(U, K, n)
    hi = min(K, n)
    if x > hi:
        return 0.0
    base = _lc(U, n)
    mode = (n + 1) * (K + 1) / (U + 2)
    tot = 0.0
    for k in range(x, hi + 1):
        if n - k > U - K:
            continue
        t = math.exp(_lc(K, k) + _lc(U - K, n - k) - base)
        tot += t
        if k > mode and t < 1e-15 * tot:
            break
    return min(1.0, tot)


def bh(ps: list[float], q: float | None = None) -> set[int]:
    """The indexes of ``ps`` kept at false discovery rate ``q`` (Benjamini-Hochberg; None: ``Q`` as it is now)."""
    q = Q if q is None else q
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    m, cut = len(ps), 0
    for k, i in enumerate(order, 1):
        if ps[i] <= q * k / m:
            cut = k
    return set(order[:cut])


def space(v: str) -> str:
    """The kind of value a key value is (what it could be confused with by chance): text (any field), a number of
    its domain, or a combination of those (a key of several fields)."""
    from .infer import SEP, SEP2
    if SEP2 in v:
        return SPACE.join(space(x) for x in v.split(SEP2))
    return v.split(SEP, 1)[0] if SEP in v else ""


def universes(rows: list[dict]) -> Counter:
    """How many distinct values of each kind the sample holds (the sets the chance test draws from)."""
    from .flat import values
    from .infer import keyable, vkey
    seen: dict = defaultdict(set)
    nums = set()
    for r in rows:
        for p, v in r.items():
            if p in ("source", "type", "id"):
                continue
            for x in values(v):
                if keyable(x):
                    k = vkey(p, x)
                    sp = space(k)
                    seen[sp].add(k)
                    if sp:
                        nums.add(str(x))
    out = Counter({s: len(vs) for s, vs in seen.items()})
    out[NUMBERS] = len(nums)
    return out


NUMBERS = "\x00#"


def universe(U: Counter, sp: str) -> int:
    """The values a side of kind ``sp`` is drawn from: every text value; every number the sample holds (a domain's
    numbers are a range of them: run numbers 101 to 460 are all the run numbers, and two sets of them overlap by
    force, not by chance, when drawn from the run numbers alone); the combinations of its parts'."""
    if SPACE in sp:
        n = 1
        for part in sp.split(SPACE):
            n *= universe(U, part)
        return n
    if sp:
        return max(2, U.get(sp, 2), U.get(NUMBERS, 2))
    return max(2, U.get(sp, 2))


def _sketch(vals: set) -> set:
    from .profile import h64
    return set(sorted(h64(v) for v in vals)[:SKETCH]) if len(vals) > SKETCH else {h64(v) for v in vals}


def pairs(sets: dict) -> set:
    """The pairs of sides whose values may overlap: those sharing one of their smallest hashes, or one holding a
    value of the other's sketch (coordinated sampling: two sets that share many values share some of their
    smallest)."""
    from .profile import h64
    sk = {k: _sketch(v) for k, v in sets.items()}
    inv: dict = defaultdict(set)
    for k, hs in sk.items():
        for h in hs:
            inv[h].add(k)
    out = set()
    for k, v in sets.items():
        hits = set()
        # (past 4 sketches' worth, the values of smallest hash: coordinated with the sketches, and the same values
        # whatever order the set holds them in)
        for x in v if len(v) <= 4 * SKETCH else sorted(v, key=lambda x: (h64(x), x))[:4 * SKETCH]:
            hits |= inv.get(h64(x), set())
        out |= {(k, o) for o in hits if o != k}
    return out


def test(sets: dict, U: Counter, cand: set) -> dict:
    """Each ordered pair ``(a, b)`` of ``cand`` tested for ``a ⊆ b``: ``{(a, b): {shared, contained, p, kept}}``, kept
    when beyond chance (at ``Q`` over every pair) and most of ``a``'s values ``b``'s (``FLOOR``)."""
    from .infer import spread
    out, ps, keys = {}, [], []
    kind: dict = {}

    def space_of(k):                 # (a side's commonest kind of value, over 50 of its values spread in sorted order)
        if k not in kind:
            c = Counter(space(v) for v in spread(sorted(sets[k]), 50))
            kind[k] = min(c.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        return kind[k]
    for a, b in sorted(cand):
        A, B = sets[a], sets[b]
        if not A or not B:
            continue
        sa, sb = space_of(a), space_of(b)
        if sa != sb:
            continue
        x = len(A & B)
        p = tail(x, universe(U, sa), len(B), len(A))
        out[(a, b)] = {"shared": x, "contained": round(x / len(A), 4), "p": p, "kept": False, "significant": False}
        ps.append(p)
        keys.append((a, b))
    for i in bh(ps):
        e = out[keys[i]]
        e["significant"] = True
        e["kept"] = e["contained"] >= FLOOR
    for k, keep in OVERRIDE.items():
        if k in out:
            out[k]["kept"] = keep
    return out


class DSU:
    def __init__(self):
        self.p: dict = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if rb < ra:
                ra, rb = rb, ra
            self.p[rb] = ra


def own_life(rows, cls, members: list, core: dict) -> bool:
    """A group of classes whose objects live a life of their own: several kinds of event, and its objects several
    events each, most of them of more than one kind (a rollout started, progressing, completed); never one kind of
    event (a flag done: a step of the flags created)."""
    from .infer import FAM_ST, LABELS
    kinds = {LABELS.get(c, (c,))[0] for c in members}
    if len(kinds) < 2 or not any(FAM_ST.get(k) for k in kinds):
        return False
    n = sum(len(cls[c]) for c in members)
    objs: dict = defaultdict(set)
    for c in members:
        for v in core[c]:
            objs[v].add(LABELS.get(c, (c,))[0])
    if not objs or n < 1.5 * len(objs):
        return False
    return sum(1 for ks in objs.values() if len(ks) >= 2) >= 0.5 * len(objs)


IDENTITY = 0.9             # an identity: constant on this share of the objects seen twice or more, and one an object
AGREE = 0.9                # two classes' identities agree on this share of the objects they name alike: the same ones


def identities(rows, cls: dict, subj: dict) -> dict:
    """Each class's objects by their names: ``{class: {field: {object: value}}}``, its key (as ``""``) and each field
    besides it that names each of its objects one to one (the same value on every event of an object seen twice or more,
    ``IDENTITY`` of them, and a value of its own for each object): a Kubernetes object's uid beside its name, or its
    name beside its uid. Found from the values alone."""
    from .infer import SEP as SEPK, keyable, names_of, scalar
    out: dict = {}
    for c, ix in cls.items():
        if c not in subj:
            continue
        by: dict = defaultdict(list)
        for i in ix:
            ks = names_of(rows[i], subj[c])
            if ks:
                by[ks[0]].append(i)
        multi = [k for k, js in by.items() if len(js) >= 2]
        if len(multi) < 2:
            continue
        key = set(subj[c].get("key") or ())
        have = Counter(p for i in ix for p in rows[i])
        got = {"": {k: str(k).rsplit(SEPK, 1)[-1] for k in by}}
        for p, n in have.items():
            if p in key or n < 0.9 * len(ix):
                continue
            vals: dict = {}
            steady = 0
            for k, js in by.items():
                vs = {scalar(rows[j].get(p)) for j in js}
                if len(vs) == 1:
                    (v,) = vs
                    if v is not None and isinstance(v, str) and keyable(v):
                        vals[k] = v
                        steady += len(js) >= 2
            if steady >= IDENTITY * len(multi) and len(vals) >= IDENTITY * len(by) and \
                    len(set(vals.values())) == len(vals):
                got[p] = vals
        if len(got) > 1:
            out[c] = got
    return out


def _form(v: str) -> tuple:
    """A name's form, coarser than ``infer.value_shape``: its length and the kinds of character in it (two uids are of
    one form whatever their letters and digits)."""
    return len(v), any(ch.isalpha() for ch in v), any(ch.isdigit() for ch in v), \
        "".join(sorted({ch for ch in v if not ch.isalnum()}))


def identity(ids: dict, a: str, b: str) -> bool | None:
    """Whether two classes are about the same objects, by their names (``identities``): their objects matched by a
    name each holds alike (a value of one name of each), True when another name of each agrees on the matched objects
    (``AGREE``: a pod's watch and its events, by its uid); False when names of one shape never agree on them (an
    autoscaler and the Deployment it scales, both named web, each its own uid: two objects); None when it cannot be
    told. A name that only copies the one they were matched by (a label equal to the name) says nothing."""
    ia, ib = ids.get(a), ids.get(b)
    if not ia or not ib:
        return None
    alike = False
    for fa, va in ia.items():
        for fb, vb in ib.items():
            inv = {v: o for o, v in vb.items()}
            matched = [(oa, inv[v]) for oa, v in va.items() if v in inv]
            if len(matched) < 2:
                continue
            for ga, wa in ia.items():
                if ga == fa or sum(wa.get(oa) == va[oa] for oa, _ in matched) >= AGREE * len(matched):
                    continue
                for gb, wb in ib.items():
                    if gb == fb or sum(wb.get(ob) == vb[ob] for _, ob in matched) >= AGREE * len(matched):
                        continue
                    both = [(wa[oa], wb[ob]) for oa, ob in matched if oa in wa and ob in wb]
                    if len(both) < 2:
                        continue
                    same = sum(x == y for x, y in both)
                    if same >= AGREE * len(both):
                        return True
                    if not same and {_form(x) for x, _ in both} & {_form(y) for _, y in both}:
                        alike = True
    return False if alike else None


def object_types(rows, times, cls: dict, subj: dict, core: dict, U: Counter, fields: dict) -> dict:
    """The classes as kinds of object (module docstring): ``{groups: {root: [classes]}, tests: [...], relations:
    [{from, to, contained, p}]}``. ``fields``: each class's fields (those in 90% of its events).

    Two classes whose identities say their objects are others (``identity``: the same names, each its own uid) are never
    one kind, however their keys' values meet: every union below is refused when it would put two such together, and
    those whose identities agree are joined first, so that a class naming both (an Event about the Deployment web)
    goes with the one its identity agrees with."""
    from .infer import LABELS, lifecycle_kin, value_shape
    names = sorted(subj)
    sets = {c: core[c] for c in names if len(core[c]) >= 2}
    tested = test(sets, U, pairs(sets))
    kept = {k for k, e in tested.items() if e["kept"]}
    ids = identities(rows, cls, subj)
    told = {}
    for a in ids:
        for b in ids:
            if a < b:
                told[(a, b)] = told[(b, a)] = identity(ids, a, b)
    apart = {k for k, v in told.items() if v is False}
    d = DSU()
    for c in names:
        d.find(c)
    members = {c: {c} for c in names}

    def union(a, b) -> None:
        ra, rb = d.find(a), d.find(b)
        if ra == rb:
            return
        if apart and any((x, y) in apart for x in members[ra] for y in members[rb]):
            return                                     # (two kinds of object by their own identities)
        d.union(a, b)
        r = d.find(a)
        members[r] = members.pop(ra) | members.pop(rb)
    for a, b in sorted((k for k in kept if (k[1], k[0]) in kept and k[0] < k[1]),
                       key=lambda k: (told.get(k) is not True, k)):
        union(a, b)                                    # contained both ways: one kind of object (agreeing ones first)
    # one lifecycle cut by the record read (the flags created in it mostly not done yet, those done in it mostly
    # created before it): few values shared, and no chance test can show it; one source, keyed by one domain, values of
    # one shape (infer.lifecycle_kin)
    met = {frozenset(k) for k in tested}
    for a in names:
        for b in names:
            if a < b and d.find(a) != d.find(b) and frozenset((a, b)) in met and lifecycle_kin(a, b, subj, core):
                union(a, b)
    # one source and type split by a discriminator, keyed by the same field, the fields of one within the other's (an
    # alert per alert name): one kind of object, whatever values they share
    def alone(x):                    # (its group holds only it, or siblings of it keyed by the same field)
        if SIBLINGS_ANY:
            return True
        r = d.find(x)
        return all(y.split("[")[0] == x.split("[")[0] and subj[y]["key"] == subj[x]["key"]
                   for y in names if d.find(y) == r)
    for a in names:
        for b in names:
            if a < b and a.split("[")[0] == b.split("[")[0] and LABELS.get(a, (a,))[0] != a \
                    and subj[a]["key"] == subj[b]["key"] and len(core[a]) >= 2 and len(core[b]) >= 2 \
                    and d.find(a) != d.find(b) and alone(a) and alone(b) \
                    and (fields.get(a, set()) <= fields.get(b, set()) or fields.get(b, set()) <= fields.get(a, set())) \
                    and _shape(core[a], value_shape) == _shape(core[b], value_shape):
                union(a, b)
    groups = defaultdict(list)
    for c in names:
        groups[d.find(c)].append(c)
    # a group contained one way in another: a step of its objects (merged), or another kind of object it names (a
    # relation); the tightest container (the fewest values holding it) is the one it is of
    dom = {g: set().union(*(core[c] for c in cs)) for g, cs in groups.items()}
    gsets = {g: v for g, v in dom.items() if len(v) >= 2}
    gt = test(gsets, U, pairs(gsets))
    relations, merge = [], []
    for g in sorted(groups):
        outs = [(e["shared"] / max(1, len(dom[h])), h, e) for (a, h), e in gt.items()
                if a == g and e["kept"] and not gt.get((h, g), {}).get("kept")]
        if not outs:
            continue
        _, h, e = max(outs, key=lambda x: (x[0], -len(dom[x[1]]), x[1]))
        if own_life(rows, cls, groups[g], core):
            relations.append({"from": g, "to": h, "contained": e["contained"], "p": e["p"], "shared": e["shared"]})
        else:
            merge.append((g, h))
    for g, h in merge:
        union(g, h)
    out = defaultdict(list)
    for c in names:
        out[d.find(c)].append(c)
    rel = []
    for r in relations:
        a, b = d.find(r["from"]), d.find(r["to"])
        if a != b:
            rel.append({**r, "from": a, "to": b})
    ev = [{"a": a, "b": b, **e} for (a, b), e in tested.items() if e["significant"]]
    return {"groups": dict(out), "tests": ev, "relations": rel}


def _shape(vals: set, value_shape) -> str:
    from .infer import commonest_shape
    return commonest_shape(vals)


def follow(spans: dict, of: dict, seed: int = 0) -> tuple[float, float, int]:
    """How often the objects naming one value follow one another in time (each one's span after the one before),
    over the values named by several, and the same with the values given to the objects at random: ``(share,
    chance, pairs)``."""
    def share(assign):
        by = defaultdict(list)
        for o, v in assign.items():
            by[v].append(spans[o])
        tot = ok = 0
        for ss in by.values():
            if len(ss) < 2:
                continue
            ss.sort()
            for (a0, a1), (b0, b1) in zip(ss, ss[1:]):
                tot += 1
                ok += b0 >= a1
        return (ok / tot if tot else 0.0), tot
    got, n = share(of)
    objs, vals = list(of), list(of.values())
    rnd = random.Random(seed or len(objs))
    null = []
    for _ in range(SHUFFLES):
        rnd.shuffle(vals)
        null.append(share(dict(zip(objs, vals)))[0])
    return got, sum(null) / len(null), n


def references(rows, times, cls: dict, subj: dict, groups: dict, items: dict, life: dict, fields: dict, U: Counter,
               once: set, event_ids: set) -> dict:
    """Each class's fields (not its key) naming another kind's objects (module docstring): ``{members: {group:
    {class: [fields]}}, links: {group: [{field, to, relation, ...}]}, tests: [...]}``. ``items``: each group's objects
    (its key values, single-valued) -> their rows; ``life``: the groups that are objects with a lifecycle (not
    readings), the only ones events can be about."""
    from .infer import keyable, scalar, vkey
    gof = {c: g for g, cs in groups.items() for c in cs}
    dom = {g: {k[0] for k in items[g] if len(k) == 1} for g in life if g in items}
    sides, meta = {}, {}
    for c, ix in cls.items():
        g = gof.get(c)
        key = set(subj[c]["key"]) if c in subj else set()
        k0 = subj[c]["key"][0] if c in subj and not composite(subj, c) else None
        for p in sorted(fields.get(c, ())):
            if p in ("source", "type", "id", "causedby", "item") or "[" in p or p.endswith("~last") \
                    or p in (subj[c].get("equivalent") or () if c in subj else ()):
                continue
            vals = set()
            ok = True
            same = 0
            for i in ix:
                v = scalar(rows[i].get(p))
                if v is None:
                    continue
                if not keyable(v):
                    ok = False
                    break
                vals.add(vkey(p, v))
                same += k0 is not None and p != k0 and str(v) == str(scalar(rows[i].get(k0)))
            if not ok or len(vals) < 2 or same >= 0.5 * len(ix):
                continue                     # (most events naming their own object by it again: a second name of it)
            if event_ids and sum(1 for v in vals if v in event_ids) >= 0.5 * len(vals):
                continue
            sides[("f", c, p)] = vals
            meta[("f", c, p)] = (c, g, p, p in key)
    targets = {("g", g): v for g, v in dom.items() if len(v) >= 2}
    allsets = {**sides, **targets}
    cand = {(a, b) for a, b in pairs(allsets) if a[0] == "f" and b[0] == "g"}
    tested = test(allsets, U, cand)
    members: dict = defaultdict(lambda: defaultdict(list))
    links: dict = defaultdict(list)
    ev, pending = [], []
    kept = [(a, b, e) for (a, b), e in sorted(tested.items()) if e["kept"]]
    # a kind of value named by the fields of most kinds of event, of several sources (a host each event is sent from,
    # an environment): the record's envelope, never what its events are about
    reach = defaultdict(set)
    for a, b, e in kept:
        if not (ENVELOPE_OTHERS and gof.get(a[1]) == b[1]):   # (its own kinds naming their own objects: no envelope)
            reach[b[1]].add(a[1])
    srcs = {c: str(rows[ix[0]].get("source")) for c, ix in cls.items() if ix}
    others = {h: len(cls) - (len(groups.get(h) or ()) if ENVELOPE_OTHERS else 0) for h in reach}
    everywhere = {h for h, cs in reach.items() if len(cs) >= 0.5 * max(1, others[h])
                  and len({srcs.get(c) for c in cs}) >= 2}
    for a, b, e in kept:
        c, g, p, in_key = meta[a]
        h = b[1]
        rec = {"class": c, "field": p, "to": h, "contained": e["contained"], "p": e["p"], "shared": e["shared"]}
        if h in everywhere:
            ev.append({**rec, "member": False, "why": "named by most kinds of event, of several sources: an envelope"})
            continue
        if in_key:
            if composite(subj, c):
                links[g].append({**rec, "relation": "parent", "why": "a part of its own key: a child named under it (1:N)"})
            continue
        if g is None:
            members[h][c].append(p)
            ev.append({**rec, "member": True, "why": "no key of its own: its events are about the objects they name"})
            continue
        if c in once:
            links[g].append({**rec, "relation": "reference", "why": "one event an object: the objects it names"})
            ev.append({**rec, "member": False, "why": "one event an object (a person created in an organization): a link"})
            continue
        if h == g:
            # another object of its own kind: between several of them (a transfer's accounts: each named by several of
            # the class's objects), never a chain (a version's previous one, named by one)
            k0 = subj[c]["key"][0]
            by = defaultdict(set)
            for i in cls[c]:
                v = scalar(rows[i].get(p))
                if v is not None:
                    by[str(v)].add(str(scalar(rows[i].get(k0))))
            many = sum(1 for o in by.values() if len(o) >= 2) >= 0.5 * max(1, len(by))
            rec.update(named_by=round(sum(len(o) for o in by.values()) / max(1, len(by)), 2))
            if many:
                members[h][c].append(p)
                ev.append({**rec, "member": True, "why": "another object of its own kind in each event, each of several"})
            else:
                links[g].append({**rec, "relation": "reference", "why": "another object of its kind, one each: a chain"})
                ev.append({**rec, "member": False, "why": "another object of its kind, one each: a chain"})
            continue
        # objects of c's group naming each value: one at a time, in turn (a courier's orders), or at once (a node's pods)
        spans, of = {}, {}
        for k, ix in items.get(g, {}).items():
            mine = [i for i in ix if rows[i].get(p) is not None and i in cls_set(cls, c)]
            if not mine:
                continue
            vs = Counter(vkey(p, scalar(rows[i].get(p))) for i in mine)
            v, _ = vs.most_common(1)[0]
            ts = [times[i] for i in ix]
            spans[k], of[k] = (min(ts), max(ts)), v
        per = Counter(of.values())
        several = sum(1 for n in per.values() if n >= 2)
        share, base, n = follow(spans, of) if several else (0.0, 0.0, 0)
        gain = (share - base) / max(1e-9, 1 - base) if n else 0.0
        # (against chance: the pairs following one another as a binomial count at the shuffled rate)
        z = (share - base) * math.sqrt(n) / math.sqrt(max(1e-12, base * (1 - base))) if n else 0.0
        pz = 0.5 * math.erfc(z / math.sqrt(2)) if n else 1.0
        rec.update(follow=round(share, 3), chance=round(base, 3), pairs=n, gain=round(gain, 3), p_order=pz)
        pending.append((rec, g, h, several >= 0.5 * max(1, len(per)), gain))
    ok = bh([x[0]["p_order"] for x in pending])
    for k, (rec, g, h, multi, gain) in enumerate(pending):
        if k in ok and multi and gain >= GAIN:
            members[h][rec["class"]].append(rec["field"])
            ev.append({**rec, "member": True, "why": "each takes part in one of its objects at a time, several in turn"})
            if MEMBER_LINKS and g is not None and g != h:
                # (its field names the other's objects all the same: a relation too, whatever else its events are)
                links[g].append({**rec, "relation": "reference", "why": "names the other's objects, one at a time"})
        else:
            why = ("one of its objects each (1:1)" if not multi else
                   "several of its objects at once" if gain < GAIN or rec["follow"] <= rec["chance"] else
                   "not beyond chance")
            links[g].append({**rec, "relation": "reference", "why": why})
            ev.append({**rec, "member": False, "why": why})
    return {"members": {h: dict(v) for h, v in members.items()}, "links": dict(links), "tests": ev}


def named_elsewhere(rows, cls: dict, subj: dict, unit, U: Counter, event_ids: set, fingerprint) -> dict:
    """Keys for the classes no field of their own shows a key for (a courier's shift started and ended: one field, no
    attribute, a courier works every day): a field whose values are those another kind of event gives its objects
    (an inclusion dependency, either way, with a field of a keyed class) as an attribute, the same one through each
    object's events beyond chance (each order's courier the same when assigned and when delivered; a host drawn for
    each event never is). Such values are things the record names, and the class's events are about them:
    ``{class: subject}``, as ``infer.subject`` gives one."""
    from .infer import NUM_RE, keyable, scalar, vkey
    sides, own = {}, {}
    for c, ix in cls.items():
        if c in subj or len(ix) < 2:
            continue
        for p in sorted(unit.fields.get(c, ())):
            if p in ("source", "type", "id", "causedby", "item") or "[" in p:
                continue
            vs = [scalar(rows[i].get(p)) for i in ix]
            if any(v is not None and not keyable(v) for v in vs):
                continue
            d = {str(v) for v in vs if v is not None}
            if len(d) < 2 or len(d) >= 0.98 * len(ix) or (event_ids and sum(1 for v in d if v in event_ids) >= 0.5 * len(d)):
                continue
            if all(NUM_RE.match(v) for v in d) and sorted(len(v) for v in d)[len(d) // 2] < 3:
                continue
            sides[("u", c, p)] = {vkey(p, v) for v in d}
    if not sides:
        return {}
    for c, s in subj.items():
        if composite(subj, c) or c not in cls:
            continue
        k = s["key"][0]
        for q in sorted(unit.fields.get(c, ())):
            if q == k or q in ("source", "type", "id", "causedby", "item") or "[" in q:
                continue
            vs = {vkey(q, scalar(rows[i].get(q))) for i in cls[c] if scalar(rows[i].get(q)) is not None
                  and keyable(scalar(rows[i].get(q)))}
            if len(vs) >= 2:
                own[("k", c, q)] = vs
    allsets = {**sides, **own}
    cand = {(a, b) for a, b in pairs(allsets) if a[0] != b[0]}
    tested = test(allsets, U, cand)
    found: dict = {}
    seen = set()
    for (a, b), e in sorted(tested.items()):
        if not e["kept"]:
            continue
        u, k = (a, b) if a[0] == "u" else (b, a)
        if (u, k) in seen:
            continue
        seen.add((u, k))
        c2, q = k[1], k[2]
        key = subj[c2]["key"][0]
        src = str(rows[cls[c2][0]].get("source"))
        ix = unit.of(src, (key, q))
        groups = defaultdict(list)
        for i in ix:
            groups[str(scalar(rows[i].get(key)))].append(str(scalar(rows[i].get(q))))
        multi = [g for g in groups.values() if len(g) >= 2]
        if len(multi) < 5:
            continue

        def g3(gs):
            tot = sum(len(g) for g in gs)
            return sum(Counter(g).most_common(1)[0][1] for g in gs) / max(1, tot)
        got = g3(multi)
        flat = [v for g in multi for v in g]
        rnd = random.Random(len(flat))
        null = []
        for _ in range(SHUFFLES):
            rnd.shuffle(flat)
            it, sh = iter(flat), []
            for g in multi:
                sh.append([next(it) for _ in g])
            null.append(g3(sh))
        base = sum(null) / len(null)
        gain = (got - base) / max(1e-9, 1 - base)
        if gain < GAIN:
            continue
        c, p = u[1], u[2]
        card = len(sides[u])
        best = found.get(c)
        if best is None or (card, fingerprint(sides[u])) > (best["card"], fingerprint(sides[("u", c, best["key"][0])])):
            why = (f"its values are those {c2} gives its objects as {q}, the same through each one's events "
                   f"({got:.2f} against {base:.2f} at random): things the record names")
            found[c] = {"key": [p], "equivalent": [], "card": card, "rec": 1.0, "refined": None, "once": False,
                        "cands": [], "named_by": {"class": c2, "field": q, "consistency": round(got, 4),
                                                  "chance": round(base, 4)},
                        "tried": [{"path": p, "card": card, "rows": len(cls[c]), "passed": True, "det": round(got, 4),
                                   "base": round(base, 4), "lifetime": None, "why": why}]}
    return found


_CLS_SET: dict = {}


def cls_set(cls: dict, c: str) -> set:
    s = _CLS_SET.get(c)
    if s is None or s[0] is not cls[c]:
        s = _CLS_SET[c] = (cls[c], set(cls[c]))
    return s[1]


def composite(subj: dict, c: str) -> bool:
    return bool((subj[c].get("refined") or {}).get("composite"))
