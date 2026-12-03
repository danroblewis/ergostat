"""The structure an inference chose, relaxed into numbers, and the loss of a structure.

**The parameters.** One inference (``projinfer.infer``) over the bounded sample makes a few kinds of choice. Each
option of each choice gets a real number (its logit, ``theta``); its **soft weight** is the logit through a sigmoid:

- ``k:CLASS=KEY``: the key of a class of events: the one the inference chose, the other fields (or keys of several
  fields) its key search tried and passed (beyond chance: a key that fails the test is no option), or none (``""``:
  the class left unexplained);
- ``j:A|B``: whether two keyed classes are one kind of object (one weight, on when over a half): every pair the
  inference put in one kind, and every pair whose key values the join tests found each contained in the other (one
  way only is a relation between two kinds, never offered as one kind);
- ``s:CLASS=FIELD``: the state field of a class's objects: one of its fields with a few values (2 to 12), or none
  (the objects' states their kinds of event).

Field names are never read: a key, a state field, a join are paths whose values are compared. The **rounded**
structure takes, for each choice, the option of the largest weight (a join: on when its weight is over a half); it is
the structure written. Started from the inference's own (its option ``START``, the others ``-START``), the rounded
structure is the inference's own, so an untouched relaxation writes what modelling2 writes.

**The thresholds** (``THRESHOLDS``): the inference's own tests' levels (the key search's false discovery rate and
gains, the joins' and the domains' levels), each a real number ``z`` mapped into its range through a sigmoid
(``threshold_values``). A change of them is judged by running the inference again with them (``thresholds``) and scoring
the structure it chose: expensive, so a search spends few evaluations on them.

**The loss** (``Relaxation.loss``): minus projinfer's shared score of the rounded structure (``score.judge``, the one
every strategy climbs), in bits, on the bounded sample: the prior (``score.prior``: each kind of object, each class it
takes, each field it names) plus the windowed prequential code of every event in one code (fitted on the earlier,
scored on the later), each event breaking an invariant charged as unexplained and more: a key of few values, a
constant, records, objects born twice (a class that comes once in nine objects in ten under the inference's own key,
``once``, coming twice in an object of the structure: a key too coarse), two of the inference's lifecycles merged or
one cut, kinds whose objects never meet, a constraint of the fit broken, a kind predicting nothing of its new objects.
The code alone prefers a coarse key (one host naming many orders codes them in fewer bits); the shared score never
does. A class left unexplained is coded raw. Each structure's score is kept, so a structure scored again costs
nothing.

**The inference with a structure** (``patched``): ``infer.infer`` run with its join step wrapped, each class's key put
in place first and the kinds of object made from the structure's joins after: what is drafted from it is drafted as
modelling2 drafts. Nothing in ``projinfer`` is changed: the wrapper is set for the one call and taken off after."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from contextlib import contextmanager

from ..projinfer import score as sc
from ..projinfer.infer import scalar

OPTIONS = 6                 # keys a class may take at most (the inference's own and none included)
EDGES = 200                 # pairs of classes whose joining is a choice, at most
FIELDS = 12                 # fields of a class coded at most (its commonest)
STATES = (2, 12)            # distinct values a field of a class needs, at least and at most, to be its state field
ONCE = 0.9                  # the share of its objects a class must come once in to be a step of their lifecycle
START = 2.0                 # the logit of the inference's own option (the others: minus it)
LIMIT = 8.0                 # logits are held within plus and minus this

# (module, name, least, most, on a log scale): the inference's thresholds a search may move
THRESHOLDS = (("keys", "FDR", 1e-4, 0.2, True), ("keys", "GAIN", 0.1, 0.9, False),
              ("keys", "COARSE", 0.2, 0.8, False), ("keys", "PER_EVENT", 1.05, 3.0, False),
              ("joins", "FLOOR", 0.2, 0.9, False), ("joins", "GAIN", 0.1, 0.9, False),
              ("joins", "Q", 1e-4, 0.2, True), ("domains", "Q", 1e-4, 0.2, True))


def sig(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def logit(p: float) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p / (1 - p))


def clip(x: float, lim: float = LIMIT) -> float:
    return max(-lim, min(lim, x))


# ---- the thresholds


def _mods():
    from ..projinfer import domains, joins, keys
    return {"keys": keys, "joins": joins, "domains": domains}


def _current(mod, name: str) -> float:
    """A threshold's value now (``Q``: the default of the function reading it, ``bh`` or ``domains``)."""
    if name == "Q":
        fn = mod.bh if hasattr(mod, "bh") else mod.domains
        v = fn.__defaults__[-1]
        return float(mod.Q if v is None else v)        # (None: the module's ``Q`` as it is now, joins.bh's own)
    return float(getattr(mod, name))


def threshold_names() -> list[str]:
    return [f"{m}.{n}" for m, n, *_ in THRESHOLDS]


def threshold_z(values: dict | None = None) -> dict:
    """Each threshold's ``z`` (its value now, or as ``values`` says, mapped back through the sigmoid)."""
    mods = _mods()
    out = {}
    for m, n, lo, hi, lg in THRESHOLDS:
        v = (values or {}).get(f"{m}.{n}", _current(mods[m], n))
        u = (math.log(v) - math.log(lo)) / (math.log(hi) - math.log(lo)) if lg else (v - lo) / (hi - lo)
        out[f"{m}.{n}"] = logit(u)
    return out


def threshold_values(z: dict) -> dict:
    """Each threshold's value from its ``z`` (within its range: through a sigmoid; on a log scale where it says so)."""
    out = {}
    for m, n, lo, hi, lg in THRESHOLDS:
        k = f"{m}.{n}"
        if k not in z:
            continue
        u = sig(z[k])
        out[k] = math.exp(math.log(lo) + u * (math.log(hi) - math.log(lo))) if lg else lo + u * (hi - lo)
    return out


@contextmanager
def thresholds(values: dict | None):
    """The inference's thresholds set to ``values`` (``{"keys.FDR": 0.01, ...}``) for the block of code, then put back."""
    if not values:
        yield
        return
    mods = _mods()
    saved = []
    try:
        for m, n, *_ in THRESHOLDS:
            k = f"{m}.{n}"
            if k not in values:
                continue
            mod = mods[m]
            if n == "Q":
                fn = mod.bh if hasattr(mod, "bh") else mod.domains
                saved.append((fn, "__defaults__", fn.__defaults__))
                fn.__defaults__ = fn.__defaults__[:-1] + (float(values[k]),)
            else:
                saved.append((mod, n, getattr(mod, n)))
                setattr(mod, n, float(values[k]))
        yield
    finally:
        for obj, n, v in reversed(saved):
            setattr(obj, n, v)


# ---- the inference with a structure


def key_option(s: dict, opt: str) -> dict | None:
    """A class's subject with the key ``opt`` (its fields joined by ``+``; ``""``: none) in place of its own: one of
    the fields, or keys of several fields, its key search tried."""
    if opt == "":
        return None
    if opt == "+".join(s["key"]):
        return s
    for c in s.get("tried") or []:
        if c["path"] != opt:
            continue
        fields = list(c.get("fields") or [c["path"]])
        composite = len(fields) > 1
        return {"key": fields, "equivalent": [], "card": c.get("card", 0), "rec": c.get("rec", 1.0),
                "refined": {"path": fields[1:], "composite": True} if composite else None,
                "once": bool(c.get("once")), "cands": s.get("cands") or [], "tried": s.get("tried") or []}
    return s


@contextmanager
def patched(structure: dict | None = None, seen: dict | None = None):
    """``infer.infer`` with its join step wrapped for the block of code: ``seen`` (a dict) gets the join's own result
    (its kinds of object, its tests, its relations, each class's subject as found); ``structure`` (``Relaxation.plan``:
    ``{keys: {class: key}, groups: [[class, ...]]}``) is put in place of the inference's own choices."""
    from ..projinfer import infer as inf
    own = inf.join

    def join(rows, times, cls, subj, universe):
        if structure is not None:
            for c, opt in (structure.get("keys") or {}).items():
                if c in subj:
                    s = key_option(subj[c], opt)
                    if s is None:
                        del subj[c]
                    else:
                        subj[c] = s
        groups, core, joined = own(rows, times, cls, subj, universe)
        if seen is not None:
            seen["groups"] = {g: list(cs) for g, cs in groups.items()}
            seen["tests"] = list(joined.get("tests") or [])
        if structure is not None and structure.get("groups") is not None:
            groups, joined = _regroup(subj, joined, structure["groups"])
        return groups, core, joined

    inf.join = join
    try:
        yield
    finally:
        inf.join = own


def _regroup(subj: dict, joined: dict, parts: list) -> tuple[dict, dict]:
    of, out = {}, {}
    for cs in parts:
        cs = sorted(c for c in cs if c in subj and c not in of)
        if cs:
            out[cs[0]] = cs
            for c in cs:
                of[c] = cs[0]
    for c in sorted(subj):
        if c not in of:
            out[c] = [c]
            of[c] = c
    rel, done = [], set()
    for r in joined.get("relations") or []:
        a, b = of.get(r["from"]), of.get(r["to"])
        if a and b and a != b and (a, b) not in done:
            done.add((a, b))
            rel.append({**r, "from": a, "to": b})
    return out, {**joined, "relations": rel}


# ---- the relaxation


class Relaxation:
    """The choices of one inference over one sample, as parameters (module docstring). ``res``: ``infer``'s result;
    ``seen``: what ``patched`` saw of its join; ``rows``, ``times``: the sample as ``infer`` read it; ``cls_of_row``:
    each row's class as ``infer`` left it."""

    def __init__(self, res: dict, seen: dict, rows: list[dict], times: list[float], cls_of_row: list):
        subj = res["subjects"]
        self.rows, self.times = rows, times
        by = defaultdict(list)
        for i, c in enumerate(cls_of_row):
            if c is not None:
                by[c].append(i)
        self.all = sorted(by)
        self.idx = {c: by[c] for c in self.all}
        self.keyable = sorted(c for c in self.all if c in subj)
        self.choices: list[tuple[str, list[str]]] = []      # (choice, its options), the default option first
        # the fields coded, each class's commonest
        self.fields = {}
        for c in self.all:
            ix = self.idx[c]
            cnt = Counter(f for i in ix[:: max(1, len(ix) // 500)] for f in rows[i])
            self.fields[c] = [f for f, _ in cnt.most_common() if f not in sc.SKIP][:FIELDS]
        self.vals = [None] * len(rows)
        for c in self.all:
            fs = self.fields[c]
            for i in self.idx[c]:
                r = rows[i]
                v = {}
                for f in fs:
                    x = scalar(r.get(f))
                    if x is not None:
                        v[f] = str(x)
                self.vals[i] = v
        self.n_fields = len({f for fs in self.fields.values() for f in fs})
        for c in self.keyable:
            s = subj[c]
            own = "+".join(s["key"])
            opts = [own]
            tried = s.get("tried") or []
            passed = sorted((x for x in tried if x.get("passed") and x["path"] != own and not x.get("once")
                             and "a record" not in str(x.get("why") or "")),
                            key=lambda x: (-int(x.get("card") or 0), x["path"]))
            for x in passed:
                if x["path"] not in opts and len(opts) < OPTIONS - 1:
                    opts.append(x["path"])
            opts.append("")
            self.choices.append(("k:" + c, opts))
        for c in self.keyable:
            keyset = set(subj[c]["key"])
            cand = []
            for f in self.fields[c]:
                if f in keyset:
                    continue
                d = {self.vals[i].get(f) for i in self.idx[c][:2000]} - {None}
                if STATES[0] <= len(d) <= STATES[1]:
                    cand.append(f)
            if cand:
                self.choices.append(("s:" + c, cand[:3] + [""]))
        pairs, on = set(), set()
        for g, cs in sorted((seen.get("groups") or {}).items()):
            cs = sorted(c for c in cs if c in subj)
            for c in cs[1:]:
                pairs.add((cs[0], c))
        on = set(pairs)
        member = {c: min(cs) for cs in (seen.get("groups") or {}).values() for c in cs}
        kept = {(str(t.get("a")), str(t.get("b"))) for t in seen.get("tests") or [] if t.get("kept")}
        for a, b in kept:                     # (one kind of object holds its values both ways: a pair contained one
            if a < b and (b, a) in kept and a in subj and b in subj and member.get(a) != member.get(b):
                pairs.add((a, b))             # way is a relation between kinds, never offered as one kind)
        for a, b in sorted(pairs, key=lambda ab: (ab not in on, ab))[:EDGES]:
            self.choices.append((f"j:{a}|{b}", ["on", "off"] if (a, b) in on else ["off", "on"]))
        # the parameters: a logit per option of a choice of several, one per join (on when over a half)
        self.dims: list[str] = []
        self.of_choice: dict[str, list[int]] = {}
        self.default: list[float] = []
        for ch, opts in self.choices:
            if ch.startswith("j:"):
                self.of_choice[ch] = [len(self.dims)]
                self.dims.append(ch)
                self.default.append(START if opts[0] == "on" else -START)
            else:
                ix = []
                for n, o in enumerate(opts):
                    ix.append(len(self.dims))
                    self.dims.append(f"{ch}={o}")
                    self.default.append(START if n == 0 else -START)
                self.of_choice[ch] = ix
        self.options = dict(self.choices)
        # the classes that come once an object under the inference's own keys (a step of a lifecycle): one coming
        # again in an object of a structure is an invariant broken (objects merged: a key too coarse, a join too wide)
        self.once = set()
        for c in self.keyable:
            per = Counter()
            for i in self.idx[c]:
                k = self._obj(i, subj[c]["key"])
                if k is not None:
                    per[k] += 1
            if per and sum(1 for n in per.values() if n == 1) >= ONCE * len(per):
                self.once.add(c)
        self.all_fields = [f for f, _ in Counter(f for fs in self.fields.values() for f in fs).most_common()][:sc.FIELDS]
        self.cache: dict = {}
        self._ref = None
        self.evaluations = 0

    def _obj(self, i: int, parts) -> tuple | None:
        r = self.rows[i]
        vs = [scalar(r.get(p)) for p in parts]
        return tuple(str(v) for v in vs) if parts and all(v is not None for v in vs) else None

    # ---- parameters

    def fill(self, kept: dict | None) -> list[float]:
        """The parameters as kept (``{dim: logit}``); a dimension new since (a class new to the sample) at its start."""
        kept = kept or {}
        return [clip(float(kept[d])) if isinstance(kept.get(d), (int, float)) else x
                for d, x in zip(self.dims, self.default)]

    def named(self, theta: list[float]) -> dict:
        return {d: round(x, 4) for d, x in zip(self.dims, theta)}

    def weights(self, theta: list[float]) -> list[float]:
        return [sig(x) for x in theta]

    def rounded(self, theta: list[float]) -> dict:
        """The structure the parameters round to: each choice's option of the largest weight; a join on over a half."""
        s = {}
        for ch, opts in self.choices:
            ix = self.of_choice[ch]
            if ch.startswith("j:"):
                s[ch] = "on" if theta[ix[0]] > 0 else "off"
            else:
                best = max(range(len(ix)), key=lambda n: (theta[ix[n]], -n))
                s[ch] = opts[best]
        return s

    def own(self) -> dict:
        """The inference's own structure."""
        return {ch: opts[0] for ch, opts in self.choices}

    def sample(self, theta: list[float], rng: random.Random) -> tuple[dict, list[float]]:
        """A structure drawn from the soft weights (an option of a choice with the chance its weight's share; a join on
        with its weight), and the gradient of its log-probability by each parameter (for a score-function estimate)."""
        g = [0.0] * len(theta)
        s = {}
        for ch, opts in self.choices:
            ix = self.of_choice[ch]
            if ch.startswith("j:"):
                w = sig(theta[ix[0]])
                x = rng.random() < w
                s[ch] = "on" if x else "off"
                g[ix[0]] = (1.0 if x else 0.0) - w
                continue
            ws = [sig(theta[i]) for i in ix]
            z = sum(ws)
            ps = [w / z for w in ws]
            r, acc, pick = rng.random(), 0.0, len(ix) - 1
            for n, p in enumerate(ps):
                acc += p
                if r < acc:
                    pick = n
                    break
            s[ch] = opts[pick]
            for n, i in enumerate(ix):
                g[i] = ((1.0 if n == pick else 0.0) - ps[n]) * (1.0 - ws[n])
        return s, g

    # ---- a structure

    def keyed(self, s: dict) -> list[str]:
        return [c for c in self.keyable if s.get("k:" + c, self.options["k:" + c][0])]

    def groups(self, s: dict) -> list[list[str]]:
        keyed = self.keyed(s)
        up = {c: c for c in keyed}

        def find(x):
            while up[x] != x:
                up[x] = up[up[x]]
                x = up[x]
            return x
        for ch, _ in self.choices:
            if ch.startswith("j:") and s.get(ch) == "on":
                a, b = ch[2:].split("|", 1)
                if a in up and b in up:
                    ra, rb = find(a), find(b)
                    if ra != rb:
                        up[max(ra, rb)] = min(ra, rb)
        out = defaultdict(list)
        for c in keyed:
            out[find(c)].append(c)
        return [sorted(cs) for _, cs in sorted(out.items())]

    def state_of(self, s: dict, c: str) -> str:
        ch = "s:" + c
        return s.get(ch, self.options[ch][0]) if ch in self.options else ""

    def _entries(self, s: dict) -> tuple[list, list, int, int]:
        """The structure's events as ``score.judge`` reads them, its kinds, the fields it names and its state fields."""
        gs = self.groups(s)
        ents, seen = [], set()
        named = states = 0
        for n, cs in enumerate(gs):
            big = max(cs, key=lambda c: (len(self.idx[c]), c))
            st = self.state_of(s, big)
            keys = set()
            last: dict = {}
            for c in cs:
                parts = (s.get("k:" + c, self.options["k:" + c][0]) or "").split("+")
                keys |= set(parts)
                for i in self.idx[c]:
                    obj = self._obj(i, parts)
                    state = None
                    if st and c == big and obj is not None:
                        state = self.vals[i].get(st) or last.get(obj)
                        last[obj] = state
                    ents.append(sc.entry(i, self.times[i], c, n, obj, state, self.vals[i], parts))
                seen.add(c)
            named += len(keys) + (1 if st else 0)
            states += 1 if st else 0
        for c in self.all:
            if c not in seen:
                ents += [sc.entry(i, self.times[i], c, vals=self.vals[i]) for i in self.idx[c]]
        return ents, gs, named, states

    def reference(self) -> dict:
        """What the inference's own structure shows a structure must not break (``score.reference``): its classes that
        come once an object (``once``) and each class's lifecycle."""
        if self._ref is None:
            got = sc.reference(self._entries(self.own())[0])
            got["once"] = sorted(set(got["once"]) | self.once)
            self._ref = got
        return self._ref

    def score(self, s: dict) -> dict:
        """A structure's loss in bits (fewer is better: minus projinfer's shared score of a structure, ``score.judge``)
        and the events breaking an invariant (``broken``)."""
        self.evaluations += 1
        key = key_of(s)
        got = self.cache.get(key)
        if got is None:
            ents, gs, named, states = self._entries(s)
            keyed = {c for cs in gs for c in cs}
            prior = sc.prior(len(gs), len(keyed), named, states, len(self.all), self.n_fields)
            j = sc.judge(ents, prior, self.reference(), fields=self.all_fields)
            got = self.cache[key] = {"bits": j["bits"], "broken": round(j["blunt"] * j["events"]), "kinds": len(gs),
                                     "blunt": j["blunt"], "parts": j["parts"]}
        return got

    def loss(self, s: dict) -> float:
        return self.score(s)["bits"]

    def plan(self, s: dict) -> dict:
        """A structure as ``patched`` puts it in place: each class's key, and the kinds of object."""
        return {"keys": {c: s.get("k:" + c, self.options["k:" + c][0]) for c in self.keyable},
                "groups": self.groups(s)}

    def stateless(self, s: dict) -> set:
        """The classes whose state field the structure leaves out (none chosen where one was offered)."""
        return {c for c in self.keyable if "s:" + c in self.options and self.state_of(s, c) == ""}

    def changed(self, s: dict) -> list[str]:
        """The choices where the structure is not the inference's own."""
        return [ch for ch, opts in self.choices if s.get(ch, opts[0]) != opts[0]]


def key_of(s: dict) -> tuple:
    return tuple(sorted(s.items()))
