"""Simulated annealing over the structure of the inferred materializations (the modelling_annealing template; docs/
MODELLING_ANNEALING.md). Everything but the search is projinfer's: the event classes, each class's candidate keys and
the greedy first structure come from ``infer.infer`` (modelling2's key search), the energy is ``score.code`` (the
prequential code length in bits) and ``score.prior``, and the best structure is drafted, validated, judged and healed
by modelling2's own steps.

**The structure** is one current set of kinds of object. A kind is ``{own: {class: key fields}, via: {class: fields},
read: {class: key fields}, state: field | None}``: the event classes it takes by their own key (a key of one field or
of several), the classes it takes as the objects they name (a join), the reading classes it keeps as infer found them
(never moved), and the field its states are read from (None: its kinds of event).

**The energy** of a structure is its description length, in bits an event of the sample (fewer is better):
projinfer's shared score of a structure (``score.judge``, the one every strategy climbs: the window's events coded in
one code, which object, its kind of event given its state, its values given the object; its prior, ``score.prior``;
each event breaking an invariant, a key of few values, a constant, records, two lifecycles merged, objects born twice,
kinds whose objects never meet, charged as unexplained and more, against infer's own structure as the reference),
plus ``violation`` bits for each object breaking its own fit's constraints (born mid-life, born twice, moving after
finished, an attribute changed), plus ``unexplained`` bits for each event no kind takes.

**A step** proposes one random neighbour (one structural move: another key for a class, a field added to or dropped
from a key, a class put apart as a kind of its own, two kinds merged, a class moved to another kind, another state
field, a join added or dropped, a class dropped or taken), and accepts it by the Metropolis rule at temperature ``T``:
always when its energy is no higher, else with probability ``exp(-dE / T)``. ``T`` is a stock: each step cools it by
``cooling`` (``T * 0.98``); new data or drift reheats it (``heat``). The best structure seen is kept apart, and it is
the one drafted: never a worse one because the walk accepted it.

Deterministic given the seed (``random.Random(f"{seed}:{step}")``, every choice made over sorted lists). Standard
library only."""

from __future__ import annotations

import json
import math
import random
import time
import zlib
from collections import Counter, defaultdict

from ..projinfer import infer as inf
from ..projinfer import score as sc

T0 = 0.2                  # the temperature a first walk starts at (bits an event)
COOLING = 0.98            # each step leaves this share of the temperature
T_MIN = 0.002             # at or under this, the walk rests (cold)
REHEAT = 0.1              # new data or drift heats the walk to at least this
UNEXPLAINED = 2.0         # bits an event no kind takes costs, over its raw code
VIOLATION = 8.0           # bits an object breaking its kind's constraints costs
MOST = 6000               # events the energy is measured on at most (the sample's newest, the same for every structure)
FIELDS = 48               # fields coded at most (the window's commonest)
KEY_MOST = 3              # fields of a key at most
CANDS = 8                 # candidate key fields a class at most
JOIN = 0.1                # kinds merged, or a class moved, only when this share of the fewer objects meet
STATE_VALUES = 12         # values a state field has at most
NOT_KEYS = frozenset({"id", "causedby", "seq", "time", "source", "type"})
MOVES = ("key", "extend", "shrink", "split", "merge", "move", "state", "join", "unjoin", "drop", "cover")


def _h(x) -> int:
    return zlib.crc32(str(x).encode())


def sig(kind: dict) -> str:
    """A kind's signature: the same structure, the same string."""
    return json.dumps([sorted((c, list(k)) for c, k in kind["own"].items()),
                       sorted((c, list(k)) for c, k in kind["via"].items()), kind["state"]])


class Context:
    """One pass's sample: the rows, their classes and candidates, and the energies already computed."""

    def __init__(self, rows: list[dict], times: list[float], res: dict, unexplained: float = UNEXPLAINED,
                 violation: float = VIOLATION):
        self.rows, self.times, self.res = rows, times, res
        self.unexplained_bits, self.violation_bits = unexplained, violation
        self.cls: dict = defaultdict(list)
        for i, c in enumerate(inf.cls_of_row):
            if c is not None:
                self.cls[c].append(i)
        self.subj = res.get("subjects") or {}
        self.reading = {c for pj in res["materializations"] for c, v in pj["classes"].items() if v.get("reading")}
        self.classes = sorted(c for c in self.cls if c not in self.reading)
        self.n = max(1, sum(len(self.cls[c]) for c in self.classes))
        self.n_fields = len({p for i in inf.spread(range(len(rows)), 2000) for p in rows[i]})
        self._vals: dict = {}
        self._cands: dict = {}
        self._states: dict = {}
        self._ok: dict = {}
        self._energy: dict = {}
        self._window = None
        self._fields: list = []
        self.cache: dict = {}            # signature -> (bits, info)
        self._ref = None
        self.evals = 0

    # ---- what can be chosen

    def vals(self, i: int) -> dict:
        v = self._vals.get(i)
        if v is None:
            v = self._vals[i] = {p: str(x) for p, x in self.rows[i].items() if not isinstance(x, tuple)}
        return v

    def cands(self, c: str) -> list[str]:
        """The class's candidate key fields: its subject's (infer's) first, then any field nine events in ten carry,
        keyable, of two values or more, by how often its values recur."""
        got = self._cands.get(c)
        if got is not None:
            return got
        out = []
        s = self.subj.get(c) or {}
        for p in list(s.get("key") or []) + [x["path"] for x in sorted(s.get("cands") or [], key=lambda x: (-x["card"], x["path"]))]:
            if p not in out:
                out.append(p)
        ix = self.cls.get(c) or []
        look = inf.spread(ix, 300)
        have = Counter(p for i in look for p in self.rows[i])
        scored = []
        for p, k in have.items():
            if p in out or p in NOT_KEYS or k < 0.9 * len(look):
                continue
            vs = [inf.scalar(self.rows[i].get(p)) for i in look]
            vs = [str(v) for v in vs if v is not None]
            if not vs or not all(inf.keyable(v) for v in vs):
                continue
            cnt = Counter(vs)
            if len(cnt) < 2:
                continue
            rec = sum(k_ for k_ in cnt.values() if k_ >= 2) / len(vs)
            scored.append((-rec, -len(cnt), p))
        out += [p for _, _, p in sorted(scored)]
        self._cands[c] = out[:CANDS]
        return self._cands[c]

    def ok_key(self, c: str, key) -> bool:
        """A key worth proposing: ``score.FEW`` values or more (a field of three values is no key). Whether a key of
        more but still few values (a host of six) merges objects is the score's to say (``score.judge``: its objects
        born twice); a share of the events' values is not asked, since a few subscriptions living the whole record
        are few objects of many events."""
        k = (c, tuple(key))
        got = self._ok.get(k)
        if got is None:
            look = inf.spread(self.cls.get(c) or [], 400)
            vs = {tuple(str(inf.scalar(self.rows[i].get(p))) for p in key) for i in look}
            got = self._ok[k] = len(vs) >= sc.FEW
        return got

    def state_cands(self, kind: dict) -> list:
        """The kind's candidate state fields: a word of two to ``STATE_VALUES`` values, carried by half its events or
        more, not of its keys."""
        k = json.dumps(sorted(kind["own"]))
        got = self._states.get(k)
        if got is not None:
            return got
        ix = [i for c in sorted(kind["own"]) for i in inf.spread(self.cls.get(c) or [], 300)]
        keys = {p for v in kind["own"].values() for p in v}
        have = defaultdict(set)
        n = Counter()
        for i in ix:
            for p, v in self.rows[i].items():
                if p in NOT_KEYS or p in keys or not isinstance(v, str) or not inf.token_like(v):
                    continue
                n[p] += 1
                if len(have[p]) <= STATE_VALUES:
                    have[p].add(v)
        out = sorted(p for p, vs in have.items() if 2 <= len(vs) <= STATE_VALUES and n[p] >= 0.5 * max(1, len(ix)))
        self._states[k] = out
        return out

    # ---- the energy

    def subject(self, c: str, key) -> dict:
        s = self.subj.get(c)
        if s is not None and list(s["key"]) == list(key):
            return s
        return {"key": list(key), "equivalent": [], "refined": {"composite": True} if len(key) > 1 else None}

    def obj(self, i: int, s: dict):
        if any(inf.scalar(self.rows[i].get(p)) is None for p in s["key"][:1]):
            return None
        v, rest = inf.ident(self.rows[i], s)
        if v is None:
            return None
        return (v,) + tuple(rest)

    def members(self, kind: dict) -> tuple[list, set]:
        """The kind's events ``(row, object or None, the fields naming it)`` and its objects."""
        out, objs = [], set()
        for c in sorted(kind["own"]):
            s = self.subject(c, kind["own"][c])
            named = tuple(kind["own"][c])
            for i in self.cls.get(c) or ():
                o = self.obj(i, s)
                out.append((i, o, named))
                if o is not None:
                    objs.add(o)
        for c in sorted(kind["via"]):
            for i in self.cls.get(c) or ():
                for p in kind["via"][c]:
                    x = inf.scalar(self.rows[i].get(p))
                    if x is None or not inf.keyable(x):
                        continue
                    o = (inf.vkey(p, x),)
                    if o in objs:
                        out.append((i, o, (p,)))
                        break
        return out, objs

    def kind(self, kind: dict) -> tuple[list, set]:
        """The kind's members and objects, kept by its signature."""
        k = sig(kind)
        got = self.cache.get(k)
        if got is None:
            got = self.cache[k] = self.members(kind)
        return got

    def objs(self, kind: dict) -> set:
        return self.kind(kind)[1]

    def window(self) -> list[int]:
        """The events every structure is scored on: the sample's (readings left out), or its newest ``MOST`` in time
        when it has more (whole stretches of time, the same for every structure, so that energies compare)."""
        if self._window is None:
            ix = sorted((i for c in self.classes for i in self.cls[c]), key=lambda i: (self.times[i], i))
            self._window = ix[-MOST:]
            have = Counter(f for i in self._window[:: max(1, len(self._window) // 2000)] for f in self.vals(i))
            self._fields = [f for f, _ in sorted(have.items(), key=lambda kv: (-kv[1], kv[0]))
                            if f not in sc.SKIP][:FIELDS]
        return self._window

    def reference(self) -> dict:
        """What infer's own structure (the seed) shows a structure must not break (``score.reference``): the classes
        that come once an object, and each class's lifecycle."""
        if self._ref is None:
            win = self.window()
            inside = set(win)
            ents = []
            for n, k in enumerate(seed_of(self)[0]):
                for i, o, named in self.kind(_plain(k))[0]:
                    if i in inside and o is not None:
                        ents.append(sc.entry(i, self.times[i], inf.cls_of_row[i], n, o))
            self._ref = sc.reference(ents)
        return self._ref

    def energy(self, struct: list) -> float:
        """Bits an event of the sample, under the structure: projinfer's shared score of a structure (``score.judge``:
        the window's events coded together, each about the object its kind names, an event about objects of two kinds
        coded once with its first, the others raw; the kinds' priors; each event breaking an invariant, or of a kind
        predicting nothing of its new objects, charged as unexplained and more), plus ``violation`` bits an object
        breaking its fit's constraints and ``unexplained`` bits an event no kind takes."""
        key = json.dumps(sorted(sig(k) for k in struct))
        got = self._energy.get(key)
        if got is not None:
            return got
        self.evals += 1
        win = self.window()
        inside = set(win)
        ents = []
        taken: set = set()
        covered: set = set()
        pri = 0.0
        for n, k in enumerate(struct):
            mem, _ = self.kind(k)
            sf = k["state"]
            keys = {p for v in k["own"].values() for p in v} | {p for v in k["via"].values() for p in v}
            states = set()
            last: dict = {}
            for i, o, named in sorted(mem, key=lambda x: (self.times[x[0]], x[0])):
                if o is not None:
                    taken.add(i)
                if i not in inside:
                    continue
                st = None
                if o is not None:
                    covered.add(i)
                    if sf is not None:
                        x = self.rows[i].get(sf)
                        st = str(x) if x is not None and not isinstance(x, tuple) else last.get(o)
                        last[o] = st
                        if st is not None:
                            states.add(st)
                ents.append(sc.entry(i, self.times[i], inf.cls_of_row[i], n, o, st, self.vals(i), named))
            pri += sc.prior(1, len(k["own"]) + len(k["via"]), len(keys) + (sf is not None), len(states),
                            len(self.cls), self.n_fields)
        ents += [sc.entry(i, self.times[i], inf.cls_of_row[i], vals=self.vals(i)) for i in win if i not in covered]
        got = sc.judge(ents, pri, self.reference(), fields=self._fields, most=None)
        broke = sum(got.get("constraints", {}).values())
        left = sum(len(self.cls[c]) for c in self.classes) - len(taken)
        per = max(1, got["scored"])
        e = ((got["bits"] - pri) / per + pri / self.n + self.violation_bits * broke / per
             + self.unexplained_bits * max(0, left) / self.n)
        self._energy[key] = e
        return e


# ---- the structure infer found (the seed), kept between passes, and the materializations of the best


def seed_of(ctx: Context) -> tuple[list, list]:
    """The greedy structure infer found: its kinds (each with a lifecycle class of its own), and the materializations of
    readings alone (passed through as they are)."""
    kinds, fixed = [], []
    for pj in ctx.res["materializations"]:
        own, via, read = {}, {}, {}
        for c, v in sorted(pj["classes"].items()):
            if v.get("via") == "reference":
                via[c] = list(v["key"])
            elif v.get("reading"):
                read[c] = list(v["key"])
            else:
                own[c] = list(v["key"])
        if not own:
            fixed.append(pj)
            continue
        kinds.append({"own": own, "via": via, "read": read, "state": pj.get("state_field"), "seed": pj["id"]})
    return kinds, fixed


def restore(ctx: Context, saved: list | None, seen: list | None) -> tuple[list, int]:
    """The structure kept from the last pass, on this pass's sample: classes gone left out, new classes put where infer
    put them (with a class of theirs already in a kind, there; else as infer's kind). Also how many classes are new."""
    seed, _ = seed_of(ctx)
    if not saved:
        return [_plain(k) for k in seed], len(ctx.classes)
    now = set(ctx.classes)
    out = []
    for k in saved:
        own = {c: v for c, v in k["own"].items() if c in now}
        if not own:
            continue
        out.append({"own": own, "via": {c: v for c, v in k.get("via", {}).items() if c in ctx.cls},
                    "read": {c: v for c, v in k.get("read", {}).items() if c in ctx.cls}, "state": k.get("state")})
    old = set(seen or [])
    new = [c for c in ctx.classes if c not in old]
    where = {c: n for n, k in enumerate(out) for c in k["own"]}
    for k in seed:
        mine = [c for c in k["own"] if c in new and c not in where]
        if not mine:
            continue
        home = next((where[c] for c in sorted(k["own"]) if c in where), None)
        if home is None:
            out.append(_plain({**k, "own": {c: k["own"][c] for c in mine}}))
            home = len(out) - 1
        else:
            out[home] = {**out[home], "own": {**out[home]["own"], **{c: k["own"][c] for c in mine}}}
        for c in mine:
            where[c] = home
    return out, len(new)


def _plain(k: dict) -> dict:
    return {"own": dict(k["own"]), "via": dict(k.get("via") or {}), "read": dict(k.get("read") or {}),
            "state": k.get("state")}


# ---- the moves


def propose(ctx: Context, struct: list, rng: random.Random) -> tuple[list, str] | None:
    """One random neighbour of the structure: a single structural move (None when the move drawn cannot be made)."""
    move = MOVES[rng.randrange(len(MOVES))]
    out = list(struct)
    if move == "cover":
        taken = {c for k in struct for c in k["own"]}
        free = [c for c in ctx.classes if c not in taken]
        if not free:
            return None
        c = free[rng.randrange(len(free))]
        ps = [p for p in ctx.cands(c) if ctx.ok_key(c, [p])]
        if not ps:
            return None
        out.append({"own": {c: [ps[0]]}, "via": {}, "read": {}, "state": None})
        return out, f"cover {c}"
    if not struct:
        return None
    n = rng.randrange(len(struct))
    k = struct[n]
    own = sorted(k["own"])
    c = own[rng.randrange(len(own))]
    key = list(k["own"][c])
    if move == "key":
        alt = [p for p in ctx.cands(c) if [p] != key and ctx.ok_key(c, [p])]
        if not alt:
            return None
        p = alt[rng.randrange(len(alt))]
        out[n] = {**k, "own": {**k["own"], c: [p]}}
        return out, f"key {c}: {p}"
    if move == "extend":
        alt = [p for p in ctx.cands(c) if p not in key]
        if not alt or len(key) >= KEY_MOST:
            return None
        p = alt[rng.randrange(len(alt))]
        out[n] = {**k, "own": {**k["own"], c: key + [p]}}
        return out, f"extend {c}: +{p}"
    if move == "shrink":
        if len(key) < 2:
            return None
        j = rng.randrange(len(key))
        if not ctx.ok_key(c, key[:j] + key[j + 1:]):
            return None
        out[n] = {**k, "own": {**k["own"], c: key[:j] + key[j + 1:]}}
        return out, f"shrink {c}: -{key[j]}"
    if move == "split":
        if len(own) < 2:
            return None
        rest = {x: v for x, v in k["own"].items() if x != c}
        out[n] = {**k, "own": rest}
        out.append({"own": {c: key}, "via": {}, "read": {}, "state": None})
        return out, f"split {c}"
    if move in ("merge", "move"):
        if len(struct) < 2:
            return None
        objs = ctx.objs(k) if move == "merge" else ctx.objs({"own": {c: key}, "via": {}, "read": {}, "state": None})
        others = [m for m in range(len(struct)) if m != n]
        # (only kinds whose objects meet: the same values under their keys, as infer joins classes by inclusion; two
        # kinds whose objects never meet code alike apart or together, and the prior alone would merge them)
        w = []
        for m in others:
            o = ctx.objs(struct[m])
            hit = len(objs & o)
            w.append(hit if hit >= max(2, JOIN * min(len(objs), len(o))) else 0)
        if not sum(w):
            return None
        r = rng.random() * sum(w)
        for m, x in zip(others, w):
            r -= x
            if r < 0:
                break
        b = struct[m]
        if move == "merge":
            out[m] = {"own": {**b["own"], **k["own"]}, "via": {x: v for x, v in {**b["via"], **k["via"]}.items()
                                                                  if x not in k["own"] and x not in b["own"]},
                      "read": {**b["read"], **k["read"]}, "state": b["state"] or k["state"]}
            del out[n]
            return out, f"merge {n} into {m}"
        out[m] = {**b, "own": {**b["own"], c: key}, "via": {x: v for x, v in b["via"].items() if x != c}}
        if len(own) == 1:
            del out[n]
        else:
            out[n] = {**k, "own": {x: v for x, v in k["own"].items() if x != c}}
        return out, f"move {c} to {m}"
    if move == "state":
        alt = [p for p in [None] + ctx.state_cands(k) if p != k["state"]]
        if not alt:
            return None
        p = alt[rng.randrange(len(alt))]
        out[n] = {**k, "state": p}
        return out, f"state {n}: {p}"
    if move == "join":
        objs = ctx.objs(k)
        if not objs or any(len(v) > 1 for v in k["own"].values()):
            return None
        for _ in range(6):
            x = ctx.classes[rng.randrange(len(ctx.classes))]
            if x in k["own"] or x in k["via"]:
                continue
            fs = ctx.cands(x)
            if not fs:
                continue
            p = fs[rng.randrange(len(fs))]
            look = inf.spread(ctx.cls[x], 200)
            hit = sum(1 for i in look if (inf.vkey(p, inf.scalar(ctx.rows[i].get(p))),) in objs)
            if hit >= 0.3 * len(look):
                out[n] = {**k, "via": {**k["via"], x: [p]}}
                return out, f"join {x}.{p} to {n}"
        return None
    if move == "unjoin":
        if not k["via"]:
            return None
        vs = sorted(k["via"])
        x = vs[rng.randrange(len(vs))]
        out[n] = {**k, "via": {y: v for y, v in k["via"].items() if y != x}}
        return out, f"unjoin {x} from {n}"
    if move == "drop":
        if len(own) == 1:
            del out[n]
        else:
            out[n] = {**k, "own": {x: v for x, v in k["own"].items() if x != c}}
        return out, f"drop {c}"
    return None


# ---- the walk


def heat(state: dict, level: float) -> None:
    """Reheat: the temperature raised to at least ``level`` (new data, or drift)."""
    state["T"] = max(float(state.get("T") or 0.0), level)


def walk(ctx: Context, state: dict, steps: int = 200, seconds: float = 60.0, seed: int = 0, t0: float = T0,
         cooling: float = COOLING, t_min: float = T_MIN, reheat: float = REHEAT, curve=None, log=None,
         started: float | None = None) -> dict:
    """At most ``steps`` Metropolis steps (or ``seconds``) from the state's current structure, on this pass's sample.
    ``state`` (kept between passes, plain JSON) is updated in place: ``T``, ``current``, ``best``, their energies, the
    steps, the accepted, the evaluations. ``curve(seconds, evaluations, best_energy)`` is called at each new best."""
    say = log or (lambda *a: None)
    t_start = time.perf_counter() if started is None else started
    seen = state.get("classes")
    cur, new = restore(ctx, state.get("current"), seen)
    if "T" not in state:
        state["T"] = t0
    elif new:
        heat(state, reheat)                        # new kinds of event: explore again
    state["classes"] = list(ctx.classes)
    e_cur = ctx.energy(cur)
    seed_k, _ = seed_of(ctx)
    seed_s = [_plain(k) for k in seed_k]
    e_seed = ctx.energy(seed_s)
    best, e_best = seed_s, e_seed                  # the best on this sample: the kept best, the seed, or the current
    if state.get("best"):
        kept, _ = restore(ctx, state["best"], seen)
        e_kept = ctx.energy(kept)
        if e_kept < e_best:
            best, e_best = kept, e_kept
    if e_cur < e_best:
        best, e_best = cur, e_cur
    if curve:
        curve(time.perf_counter() - t_start, ctx.evals + state.get("evals", 0), e_best)
    accepted = proposed = 0
    hist = list(state.get("history") or [])
    step0 = int(state.get("steps") or 0)
    deadline = time.perf_counter() + seconds
    for s in range(steps):
        if state["T"] <= t_min or time.perf_counter() > deadline:
            break
        rng = random.Random(f"{seed}:{step0 + s}")
        got = propose(ctx, cur, rng)
        state["T"] *= cooling                      # each step proposed cools it (the cooling flow: T times 1 - cooling)
        state["steps"] = step0 + s + 1
        if got is None:
            continue
        nxt, what = got
        e_nxt = ctx.energy(nxt)
        proposed += 1
        d = e_nxt - e_cur
        ok = d <= 0 or rng.random() < math.exp(-d / max(state["T"], 1e-12))
        hist = (hist + [1 if ok else 0])[-50:]
        if ok:
            accepted += 1
            cur, e_cur = nxt, e_nxt
            if e_cur < e_best - 1e-9:
                best, e_best = cur, e_cur
                say(f"anneal: step {state['steps']}: {what}: best {e_best:.4f} bits an event (T {state['T']:.4f})")
                if curve:
                    curve(time.perf_counter() - t_start, ctx.evals + state.get("evals", 0), e_best)
    state.update({"current": [_strip(k) for k in cur], "best": [_strip(k) for k in best], "energy": round(e_cur, 5),
                  "best_energy": round(e_best, 5), "seed_energy": round(e_seed, 5),
                  "accepted": int(state.get("accepted") or 0) + accepted,
                  "proposed": int(state.get("proposed") or 0) + proposed,
                  "evals": int(state.get("evals") or 0) + ctx.evals, "history": hist,
                  "acceptance": round(sum(hist) / len(hist), 4) if hist else None,
                  "kinds": len(best), "better_than_seed": round(e_seed - e_best, 5)})
    return state


def _strip(k: dict) -> dict:
    return {"own": k["own"], "via": k["via"], "read": k["read"], "state": k["state"]}


# ---- the best structure as infer's materializations (what modelling2's key search drafts)


def apply(ctx: Context, best: list) -> dict:
    """infer's result with its materializations those of the best structure: a kind infer found as it is, passed through;
    any other folded afresh (``infer.fold``: attributes, states, start and finished) with the state the walk chose."""
    seed_k, fixed = seed_of(ctx)
    by_sig = {sig(k): pj for k, pj in zip(seed_k, [pj for pj in ctx.res["materializations"]
                                                    if any(not v.get("reading") and v.get("via") != "reference"
                                                           for v in pj["classes"].values())])}
    out = list(fixed)
    for n, k in enumerate(best):
        pj = by_sig.get(sig(k))
        out.append(pj if pj is not None else rebuild(ctx, k, f"a{n}"))
    return {**ctx.res, "materializations": out,
            "unkeyed": [c for c in ctx.res.get("unkeyed") or [] if not any(c in k["own"] for k in best)]}


def rebuild(ctx: Context, k: dict, gid: str) -> dict:
    rows, times = ctx.rows, ctx.times
    item_rows: dict = defaultdict(list)
    used: Counter = Counter()
    labels: dict = {}
    subj = {}
    for part, reading in ((k["own"], False), (k.get("read") or {}, True)):
        for c in sorted(part):
            s = subj[c] = ctx.subject(c, part[c])
            for i in ctx.cls.get(c) or ():
                o = ctx.obj(i, s)
                if o is None:
                    continue
                item_rows[o].append(i)
                used[c] += 1
            labels[c] = {"reading": reading, "rows": used[c]}
    for c in sorted(k["via"]):
        for i in ctx.cls.get(c) or ():
            for p in k["via"][c]:
                x = inf.scalar(rows[i].get(p))
                if x is None or not inf.keyable(x):
                    continue
                o = (inf.vkey(p, x),)
                if o in item_rows:
                    item_rows[o].append(i)
                    used[c] += 1
                    break
        labels.setdefault(c, {"reading": False, "rows": used[c]})
    group = [c for c in used if used[c]]
    span_end = max(times) if times else 0.0
    f = inf.fold(rows, times, ctx.cls, ctx.subj, group, item_rows, labels, span_end, [])
    life = {c for c in group if not labels[c]["reading"]}
    if k["state"] != f["state_field"]:
        f["state_field"] = k["state"]
        f["states"] = (inf.state_stats(rows, times, item_rows, life, span_end, k["state"]) if k["state"]
                       else f["class_states"])
    f["validation"] = inf.validate(rows, times, item_rows, f, life)
    f["id"] = gid
    f["classes"] = {}
    for c in group:
        if c in k["via"] and c not in k["own"]:
            ps = k["via"][c]
            f["classes"][c] = {"key": ps, "equivalent": [], "rows": used[c], "of": len(ctx.cls[c]), "reading": False,
                               "refined": None, "mention": [], "via": "reference", "any": len(ps) > 1}
        else:
            s = subj[c]
            f["classes"][c] = {"key": list(s["key"]), "equivalent": list(s.get("equivalent") or []),
                               "rows": used[c], "of": len(ctx.cls[c]), "reading": labels[c]["reading"],
                               "refined": s.get("refined"), "status": None, "mention": [], "via": "key"}
    f["events"] = len({i for ix in item_rows.values() for i in ix})
    f["item_keys"] = list(item_rows)[:5]
    f["_item_rows"] = item_rows
    return f


def searcher(state: dict, **kw):
    """An ``infer`` for modelling2's key search (``modelling2.search(p, path, infer_=...)``): infer's own pass, then
    the walk from the kept structure, and the best structure's materializations in place of the greedy ones."""
    ux, vio = kw.pop("unexplained", UNEXPLAINED), kw.pop("violation", VIOLATION)

    def run(times, rows, vc=None, profiles=None, window=None):
        res = inf.infer(times, rows, vc, profiles, window)
        ctx = Context(rows, times, res, ux, vio)
        walk(ctx, state, **kw)
        return apply(ctx, state["best"])
    return run
