"""The (1+1) evolution strategy over sets of inferred materializations, its step size held by Rechenberg's 1/5 success rule
(as ~/chirp/iris_one_plus_one holds a classifier's: the rule written as an integral controller).

**The genome** is a set of kinds of object: ``{"kinds": [{"fams": {FAMILY: [KEY PATH, ...]}, "state": PATH | None}]}``.
A family is a ``source/type``; each family of a kind names the kind's objects by its own key paths (one id under a
different field on each kind of event: a join), all of one arity (a key of several fields: composite). ``state`` is a
field whose value is the object's state, or None: the kind of event is the state. Paths are opaque: what may be a key
or a state is decided from the values alone (``Ctx``), never from a field's name.

**One generation**: the parent makes one child by ``1 + Poisson(sigma)`` random mutations (re-key a family, add or drop
a field of a key, split a family off a kind, merge two kinds, join a family whose values are a kind's ids, drop it
again, change the state field, adopt a family no kind takes, drop a kind). Child and parent are scored on the same
evaluation set (``Scorer``):

- **bits**: projinfer's shared score of a structure (``score.judge``, the one every strategy climbs): the prior of
  writing the kinds down, every event coded prequentially in one code after one common time ``T`` (fitted before it,
  scored after it), the events no kind takes coded raw, and each event breaking an invariant (or of a kind predicting
  nothing of its new objects) charged as unexplained and more. Fewer is better.
- **blunt**: the share of the evaluation set's events left unexplained or breaking an invariant (``score.blunt``): no
  key; a kind of one object (a constant key), of one event an object (records), of a few objects each of many events
  (a coarse key); classes whose objects never meet, a join naming nothing; objects born twice; two of the search's
  lifecycles merged, or one cut; objects moved out of a finished state, or merged (an attribute changing within one).

The child replaces the parent when its bits are no worse **and** its blunt share is no worse (``SLACK``): the lesson of
iris_one_plus_one, where the smooth loss fell while the errors rose (the score rewarded hedging), so a child that
improves the score while worsening the blunt measure is **refused**, and counted apart.

**The step size**: ``ln sigma`` is a stock; the success rate of the last ``WINDOW`` children a measured auxiliary; a
goal holds it at ``TARGET`` (0.2) within ``TOLERANCE``; the controller steps ``ln sigma`` by ``gain x (rate - 0.2)``
(``control``) while the goal is missed: more than one child in five succeeding, the steps are too timid and sigma grows;
fewer, too bold, and it shrinks. Deterministic given the seed: generation ``g``'s draws are ``Random(f"{seed}:{g}")``.

Standard library only; the cost of a generation is the changed kinds' codes (each kind's code cached by its form)."""

from __future__ import annotations

import copy
import json
import math
import random
from collections import Counter, defaultdict

from ..projinfer import draft as dr
from ..projinfer import flat
from ..projinfer import infer as inf
from ..projinfer import score as sc
from ..projinfer import templates as tp

TARGET = 0.2               # Rechenberg's one child in five
TOLERANCE = 0.1            # the goal's deadband: within 0.2 +- 0.1 the controller does not step
GAIN = 0.2                 # ln sigma a step per unit of error (rate - 0.2): +0.16 at most (every child kept), -0.04
WINDOW = 20                # the children the success rate is measured over
SIGMA0 = 1.0               # the step size a fresh strategy starts from: one mutation and Poisson(1) more a child
LIMITS = (math.log(0.05), math.log(10.0))   # ln sigma kept within these
SLACK = 0.002              # the blunt share may rise this much (a share's noise) and still be no worse
EVENTS = 4000              # events in the evaluation set at most (the newest of the sample)
PRESENT = 0.9              # the share of a family's events a key field must be on
STATE_PRESENT = 0.5        # ... and a state field
STATE_MOST = 24            # distinct values a state field has at most
PATHS_MOST = 24            # key paths kept a family (the most distinct values first)
MOST_FIELDS = 3            # fields in a key at most
OVERLAP = 0.3              # the share of the smaller side's values found in the other's: a join
VALUES = 2000              # values kept of a (family, path), for the joins
OWN = frozenset({"id", "causedby", "type", "source", "seq", "time"})   # the event's own, never an object's key


def fam_of(e: dict) -> str:
    return f"{e.get('source') or ''}/{e.get('type') or ''}"


def kjson(k: dict) -> str:
    return json.dumps({"fams": {f: list(v) for f, v in sorted(k["fams"].items())}, "state": k.get("state")},
                      sort_keys=True)


def canon(g: dict) -> str:
    return json.dumps(sorted(kjson(k) for k in g["kinds"] if k["fams"]))


def normalise(g: dict) -> dict:
    g["kinds"] = sorted((k for k in g["kinds"] if k["fams"]), key=kjson)
    return g


# ---- the evaluation set


class Ctx:
    """The evaluation set: the newest ``EVENTS`` events (time ordered; ergostat's own and the readings' families left
    out: no genome explains them), flattened; each family's events, the paths it could be keyed by (on ``PRESENT`` of
    its events, ids by their values, said in the expression language) and given a state by (a word on most of its
    events, few values); the values of each for the joins; the common time ``T`` the scores fit before and score
    after; the fields every code reads."""

    def __init__(self, events: list[dict], readings=(), most: int | None = EVENTS, paths: bool = True,
                 lives: dict | None = None):
        self.lives = dict(lives or {})
        self.once: set = set()                    # families that happen once an object (``once_fams``)            # family -> the lifecycle projinfer's search found it in (two or more)
        readings = set(readings)
        evs = [e for e in events if not str(e.get("type") or "").startswith("ergostat.") and fam_of(e) not in readings]
        evs.sort(key=lambda e: (float(e.get("time") or 0.0), e.get("seq") or 0))
        if most is not None and len(evs) > most:
            evs = evs[-most:]
        self.events = evs
        self.ids = [e.get("id") for e in evs]
        self.times = [float(e.get("time") or 0.0) for e in evs]
        self.fam = [fam_of(e) for e in evs]
        self.typ = [str(e.get("type") or "") for e in evs]
        self.st = {}
        self.rows, self.vals = [], []
        for e, f in zip(evs, self.fam):
            self.st.setdefault(f, (e.get("source"), e.get("type")))
            r = tp.derive(flat.flatten(e), tp.ACTIVE)
            self.rows.append(r)
            self.vals.append({p: str(x) for p, x in r.items() if not isinstance(x, tuple)})
        self.by_fam: dict = defaultdict(list)
        for i, f in enumerate(self.fam):
            self.by_fam[f].append(i)
        self.N = len(evs)
        t0, t1 = (self.times[0], self.times[-1]) if evs else (0.0, 0.0)
        self.T = t0 + 0.5 * (t1 - t0)
        have = Counter(p for v in inf.spread(self.vals, 2000) for p in v)
        self.fields = [p for p, _ in have.most_common() if p not in sc.SKIP][:sc.FIELDS]
        self.npaths = len(have)
        self.keyp, self.statep, self.values = {}, {}, {}
        for f, ix in self.by_fam.items() if paths else ():
            self._paths(f, ix)
        # (every path that could be a key coded under every alternative: an object's key is coded as any value is,
        # cheap once its object is named, so a genome never codes a field for free by calling it a key)
        self.fields += sorted({p for ps in self.keyp.values() for p in ps} - set(self.fields))

    def _paths(self, f: str, ix: list[int]) -> None:
        look = inf.spread(ix, 400)
        pres = Counter(p for i in look for p in self.rows[i])
        keys, states = [], []
        for p, n in pres.items():
            if p in OWN or n < STATE_PRESENT * len(look):
                continue
            e = dr.expr_of(p)
            if e is None or "each(" in e:
                continue
            vs = [inf.scalar(self.rows[i].get(p)) for i in ix]
            vs = [v for v in vs if v is not None]
            if not vs:
                continue
            distinct = {str(v) for v in vs}
            if len(distinct) < 2:
                continue
            if n >= PRESENT * len(look) and sum(1 for v in vs if inf.keyable(v)) >= 0.9 * len(vs):
                keys.append((len(distinct), p))
                self.values[(f, p)] = set(list(distinct)[:VALUES])
            if len(distinct) <= STATE_MOST and all(inf.token_like(v) for v in vs[:500]):
                states.append(p)
        keys.sort(key=lambda x: (-x[0], x[1]))
        self.keyp[f] = [p for _, p in keys[:PATHS_MOST]]
        self.statep[f] = sorted(states)


# ---- the two measures (projinfer's shared score: ``score.judge``, its bits; ``score.blunt``, its blunt share)

WHY = {"one object": "one object: its key is a constant of these events",
       "records": "one event each: records, not objects",
       "coarse key": "a coarse key: a few objects each taking many events (a host, a channel)"}


class Scorer:
    """The bits and the blunt share of a genome on one evaluation set, both projinfer's shared score
    (``score.judge``: one code of the whole set, every event's object the kind's and its key's, its state the kind's
    state field's value or its kind of event, an event no kind takes coded raw; the blunt invariants and the held-out
    prediction, an event breaking one charged as unexplained; the search's lifecycles and its steps that come once an
    object, ``ctx.lives`` and ``ctx.once``, the reference). Each kind's fold (its events' objects and states) is cached
    by its form, each genome's total by its form."""

    def __init__(self, ctx: Ctx):
        self.ctx = ctx
        self.kinds: dict = {}
        self.totals: dict = {}
        self.evals = 0

    def ref(self) -> dict:
        return {"once": sorted(self.ctx.once), "lives": dict(self.ctx.lives)}

    def kind(self, k: dict) -> dict:
        key = kjson(k)
        got = self.kinds.get(key)
        if got is not None:
            return got
        ctx = self.ctx
        idx = sorted(i for f in k["fams"] for i in ctx.by_fam.get(f, ()))
        sp = k.get("state")
        keyless, objs, last = 0, set(), {}
        at = {}
        for i in idx:
            row = ctx.rows[i]
            v = tuple(inf.scalar(row.get(p)) for p in k["fams"][ctx.fam[i]])
            if any(x is None for x in v):
                keyless += 1
                continue
            obj = "/".join(map(str, v))
            objs.add(obj)
            state = None
            if sp is not None:
                x = inf.scalar(row.get(sp))
                if x is not None:
                    last[obj] = str(x)
                state = last.get(obj, "")
            at[i] = (obj, state, k["fams"][ctx.fam[i]])
        # (what makes the kind no kind of object at all, by the shared score's blunt invariants)
        ents = [sc.entry(i, ctx.times[i], ctx.fam[i], 0, at[i][0] if i in at else None) for i in idx]
        parts = sc.blunt(ents, self.ref())["parts"] if ents else {}
        why = next((WHY[w] for w in WHY if parts.get(w)), None)
        out = {"events": len(idx), "keyless": keyless, "objects": len(objs), "why": why, "at": at,
               "states": len(set(last.values())) if sp else len({ctx.typ[i] for i in idx})}
        self.kinds[key] = out
        return out

    def total(self, g: dict) -> dict:
        key = canon(g)
        got = self.totals.get(key)
        if got is not None:
            return got
        self.evals += 1
        ctx = self.ctx
        ks = [self.kind(k) for k in g["kinds"]]
        where: dict = defaultdict(list)
        for n_, (k, s) in enumerate(zip(g["kinds"], ks)):
            for i in sorted(i for f in k["fams"] for i in ctx.by_fam.get(f, ())):
                obj, state, paths = s["at"].get(i, (None, None, ()))
                where[i].append((n_, obj, state, paths))
        ents = []
        for i in range(ctx.N):
            for n_, obj, state, paths in where.get(i) or [(None, None, None, ())]:
                ents.append(sc.entry(i, ctx.times[i], ctx.fam[i], n_, obj, state, ctx.vals[i], paths))
        live = [(k, s) for k, s in zip(g["kinds"], ks) if s["events"]]
        named = sum(len(k["fams"]) * len(next(iter(k["fams"].values()))) + (k.get("state") is not None) for k, _ in live)
        pri = sc.prior(len(live), sum(len(k["fams"]) for k, _ in live), named, sum(s["states"] for _, s in live),
                       len(ctx.by_fam), ctx.npaths)
        j = sc.judge(ents, pri, self.ref(), fields=ctx.fields, most=None) if ents else \
            {"bits": pri, "blunt": 0.0, "unexplained": 0.0, "constraints": {}, "parts": {}, "predict": None}
        out = {"bits": j["bits"], "blunt": j["blunt"], "prior": round(pri, 1), "unexplained": j["unexplained"],
               "kinds": len(live), "constraints": j.get("constraints") or {}, "parts": j.get("parts") or {},
               "predict": j.get("predict")}
        self.totals[key] = out
        return out


def once_fams(ctx: Ctx, kinds: list[dict]) -> set:
    """The families that happen at most once an object, in nine objects of ten or more (ten objects at least), under
    ``kinds`` (the search's: the seed)."""
    out = set()
    sc_ = Scorer(ctx)
    for k in kinds:
        n = Counter()
        for i, (obj, _, _) in sc_.kind(k)["at"].items():
            n[(ctx.fam[i], obj)] += 1
        for f in k["fams"]:
            got = [v for (f_, _), v in n.items() if f_ == f]
            if len(got) >= 10 and sum(1 for v in got if v == 1) >= 0.9 * len(got):
                out.add(f)
    return out


# ---- the mutations (each changes the genome in place; False when it cannot here)


def _kinds(g, pred=lambda k: True):
    return [k for k in g["kinds"] if k["fams"] and pred(k)]


def _arity(k: dict) -> int:
    return len(next(iter(k["fams"].values())))


def _covered(g) -> set:
    return {f for k in g["kinds"] for f in k["fams"]}


def m_rekey(g, ctx, rng) -> bool:
    ks = _kinds(g)
    if not ks:
        return False
    k = rng.choice(ks)
    f = rng.choice(sorted(k["fams"]))
    i = rng.randrange(len(k["fams"][f]))
    choices = [p for p in ctx.keyp.get(f, ()) if p not in k["fams"][f]]
    if not choices:
        return False
    k["fams"][f][i] = rng.choice(choices)
    return True


def m_widen(g, ctx, rng) -> bool:
    ks = _kinds(g, lambda k: _arity(k) < MOST_FIELDS)
    if not ks:
        return False
    k = rng.choice(ks)
    add = {}
    for f, ps in sorted(k["fams"].items()):
        choices = [p for p in ctx.keyp.get(f, ()) if p not in ps]
        if not choices:
            return False
        add[f] = rng.choice(choices)
    for f, p in add.items():
        k["fams"][f].append(p)
    return True


def m_narrow(g, ctx, rng) -> bool:
    ks = _kinds(g, lambda k: _arity(k) >= 2)
    if not ks:
        return False
    k = rng.choice(ks)
    i = rng.randrange(_arity(k))
    for ps in k["fams"].values():
        del ps[i]
    return True


def m_split(g, ctx, rng) -> bool:
    ks = _kinds(g, lambda k: len(k["fams"]) >= 2)
    if not ks:
        return False
    k = rng.choice(ks)
    f = rng.choice(sorted(k["fams"]))
    key = k["fams"].pop(f)
    st = k.get("state") if k.get("state") in ctx.statep.get(f, ()) else None
    g["kinds"].append({"fams": {f: key}, "state": st})
    return True


def _keyvals(ctx, k: dict) -> set:
    out = set()
    for f, ps in k["fams"].items():
        out |= ctx.values.get((f, ps[0]), set())
    return out


def _overlap(a: set, b: set) -> float:
    return len(a & b) / max(1, min(len(a), len(b))) if a and b else 0.0


def m_merge(g, ctx, rng) -> bool:
    ks = _kinds(g)
    if len(ks) < 2:
        return False
    pairs = [(a, b) for i, a in enumerate(ks) for b in ks[i + 1:] if _arity(a) == _arity(b)]
    if not pairs:
        return False
    if rng.random() < 0.7:                       # (most merges are of kinds whose ids are one another's)
        near = [(a, b) for a, b in inf.spread(pairs, 60) if _overlap(_keyvals(ctx, a), _keyvals(ctx, b)) >= OVERLAP]
        if near:
            pairs = near
    a, b = rng.choice(pairs)
    a["fams"].update(b["fams"])
    b["fams"] = {}
    return True


def m_join(g, ctx, rng) -> bool:
    ks = _kinds(g, lambda k: _arity(k) == 1)
    if not ks:
        return False
    k = rng.choice(ks)
    kv = _keyvals(ctx, k)
    if not kv:
        return False
    opts = []
    for f in inf.spread(sorted(f for f in ctx.by_fam if f not in k["fams"]), 24):
        for p in ctx.keyp.get(f, ()):
            if _overlap(ctx.values.get((f, p), set()), kv) >= OVERLAP:
                opts.append((f, p))
    if not opts:
        return False
    f, p = rng.choice(opts)
    for o in g["kinds"]:
        o["fams"].pop(f, None)
    k["fams"][f] = [p]
    return True


def m_unjoin(g, ctx, rng) -> bool:
    ks = _kinds(g, lambda k: len(k["fams"]) >= 2)
    if not ks:
        return False
    k = rng.choice(ks)
    k["fams"].pop(rng.choice(sorted(k["fams"])))
    return True


def m_state(g, ctx, rng) -> bool:
    ks = _kinds(g)
    if not ks:
        return False
    k = rng.choice(ks)
    opts = sorted({p for f in k["fams"] for p in ctx.statep.get(f, ())} | {None}, key=lambda x: (x is not None, x or ""))
    opts = [p for p in opts if p != k.get("state")]
    if not opts:
        return False
    k["state"] = rng.choice(opts)
    return True


def m_adopt(g, ctx, rng) -> bool:
    cov = _covered(g)
    opts = sorted(f for f in ctx.by_fam if f not in cov and ctx.keyp.get(f))
    if not opts:
        return False
    f = rng.choice(opts)
    g["kinds"].append({"fams": {f: [rng.choice(ctx.keyp[f])]}, "state": None})
    return True


def m_drop(g, ctx, rng) -> bool:
    ks = _kinds(g)
    if not ks:
        return False
    rng.choice(ks)["fams"] = {}
    return True


OPS = {"rekey": m_rekey, "widen": m_widen, "narrow": m_narrow, "split": m_split, "merge": m_merge, "join": m_join,
       "unjoin": m_unjoin, "state": m_state, "adopt": m_adopt, "drop": m_drop}


def poisson(rng: random.Random, lam: float) -> int:
    lim, k, p = math.exp(-min(lam, 30.0)), 0, 1.0
    while True:
        p *= rng.random()
        if p <= lim:
            return k
        k += 1


def mutate(parent: dict, ctx: Ctx, rng: random.Random, sigma: float) -> tuple[dict, list[str]]:
    """One child: ``1 + Poisson(sigma)`` mutations of a copy of the parent (one that cannot apply here tried again as
    another, three times at most)."""
    for _ in range(4):
        child = copy.deepcopy(parent)
        done = []
        for _ in range(1 + poisson(rng, sigma)):
            for _ in range(4):
                name = rng.choice(sorted(OPS))
                if OPS[name](child, ctx, rng):
                    done.append(name)
                    break
        normalise(child)
        if canon(child) != canon(parent):
            return child, done
    return child, []


# ---- the strategy's state, one generation, and the step-size controller


def fresh(seed: int = 0, sigma: float = SIGMA0) -> dict:
    return {"seed": int(seed), "generation": 0, "log_sigma": math.log(sigma), "parent": {"kinds": []},
            "outcomes": [], "children": 0, "kept": 0, "dropped": 0, "refused": 0, "steps": [], "seen": [],
            "readings": [], "fam_st": {}, "seeds": {}, "parent_score": None, "history": []}


def success_rate(s: dict) -> float:
    o = s.get("outcomes") or []
    return sum(o) / len(o) if o else TARGET          # (no child yet: nothing to adapt, on target)


def generation(s: dict, ctx: Ctx, scorer: Scorer) -> dict | None:
    """One child made, scored against the parent on the same events, kept or dropped (or refused: better bits, a worse
    blunt share). Returns what happened, None when no child could be made."""
    rng = random.Random(f"{s['seed']}:{s['generation']}")
    s["generation"] += 1
    parent = s["parent"]
    child, ops = mutate(parent, ctx, rng, math.exp(s["log_sigma"]))
    if not ops:
        return None
    p, c = scorer.total(parent), scorer.total(child)
    better = c["bits"] <= p["bits"] + 1e-9
    blunt_ok = c["blunt"] <= p["blunt"] + SLACK
    kept = better and blunt_ok
    s["children"] += 1
    s["outcomes"] = (s.get("outcomes") or [])[-(WINDOW - 1):] + [kept]
    if kept:
        s["kept"] += 1
        s["parent"] = child
        s["parent_score"] = c
    else:
        s["dropped"] += 1
        s["refused"] += better and not blunt_ok
        s["parent_score"] = p
    s["history"] = (s.get("history") or [])[-199:] + [[s["generation"], s["parent_score"]["bits"],
                                                       s["parent_score"]["blunt"], int(kept)]]
    return {"ops": ops, "kept": kept, "refused": better and not blunt_ok, "parent": p, "child": c,
            "sigma": math.exp(s["log_sigma"])}


def control(s: dict, gain: float = GAIN, tolerance: float = TOLERANCE, limits=LIMITS) -> float:
    """The step-size controller: while the success rate is outside ``TARGET`` +- ``tolerance``, ``ln sigma`` stepped by
    ``gain x (rate - TARGET)`` (integral action: the 1/5 success rule), kept within ``limits``. Returns the step."""
    e = success_rate(s) - TARGET
    if abs(e) <= tolerance:
        return 0.0
    old = s["log_sigma"]
    s["log_sigma"] = min(limits[1], max(limits[0], old + gain * e))
    step = s["log_sigma"] - old
    s["steps"] = (s.get("steps") or [])[-99:] + [[s["generation"], round(step, 6)]]
    return step


# ---- the seed: what projinfer's own search found


def seed(s: dict, drafts: dict, result: dict) -> int:
    """The families projinfer's search drafted (modelling2's drafts and its inference ``result``) that the strategy has
    not seen yet, added to the parent as the kinds the search found (each draft's classes, each family its own key
    paths: the joins found); the readings' families remembered and left out. Returns the kinds added."""
    projs = result.get("materializations") or []
    readings, real = set(), set()
    added = 0
    seen = set(s.get("seen") or [])
    fam_st = s.setdefault("fam_st", {})
    for d in sorted(drafts.values(), key=lambda d: d.get("id") or ""):
        fams_d = [tuple(x) for x in d.get("families") or []]
        for st_ in fams_d:
            fam_st[f"{st_[0] or ''}/{st_[1] or ''}"] = list(st_)
        mine = {f"{a or ''}/{b or ''}" for a, b in fams_d}
        if d.get("why"):
            if str(d["why"]).startswith("readings"):
                readings |= mine | {f"{x[0] or ''}/{x[1] or ''}" for c in d.get("classes") or []
                                    if (x := inf.FAM_ST.get(inf.LABELS.get(c, (c,))[0])) is not None}
            continue
        real |= mine
        g = d.get("group")
        pj = projs[g] if isinstance(g, int) and 0 <= g < len(projs) else None
        arity = max(1, len(d.get("key") or []))
        fams = {}
        for c in d.get("classes") or []:
            v = (pj or {}).get("classes", {}).get(c) if pj else None
            st_ = inf.FAM_ST.get(inf.LABELS.get(c, (c,))[0])
            if not v or st_ is None or tuple(st_) not in fams_d:
                continue
            f = f"{st_[0] or ''}/{st_[1] or ''}"
            key = list(v["key"])[:arity]
            if len(key) == arity and f not in seen and f not in fams and all(
                    (e := dr.expr_of(p)) is not None and "each(" not in e for p in key):
                fams[f] = key
        if fams:
            sp = d.get("state_path")
            sp = sp if sp and (e := dr.expr_of(sp)) is not None and "each(" not in e else None
            k = {"fams": fams, "state": sp}
            s["parent"]["kinds"].append(k)
            s.setdefault("seeds", {})[kjson(k)] = d.get("id")
            if len(fams) >= 2:
                s.setdefault("lives", {}).update({f: d.get("id") for f in fams})
            added += 1
    s["readings"] = sorted((set(s.get("readings") or []) | readings) - real)
    s["seen"] = sorted(seen | {f"{a or ''}/{b or ''}" for d in drafts.values() for a, b in d.get("families") or []})
    normalise(s["parent"])
    return added
