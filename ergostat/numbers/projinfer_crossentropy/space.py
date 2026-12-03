"""The structural choices one inference (``projinfer.infer``) leaves open, and the score of a structure.

A **structure** is one answer to every choice:

- ``k:CLASS`` - the key of a class of events: the one ``infer`` chose, another field or key of several fields its
  key search tried (passed or not), or none (the class left unexplained);
- ``j:A|B`` - whether two keyed classes are one kind of object (``on``/``off``): every pair ``infer`` put in one kind
  (a star from the kind's first class), and every pair whose key values the join tests found related beyond chance.

Its **score** is the bits it codes the sample in (fewer is better), ``projinfer.score``'s description length: the prior
(``score.prior``: each kind, each class it takes, each field it names) plus, per kind of object, the windowed
prequential code of its events (``score.code``: fitted on the earlier events, scored on the later), plus ``PENALTY``
bits for each object breaking what the fit showed (born mid-life, born twice, moving after it finished, an attribute
taking two values: ``code``'s constraints), plus ``doubt`` bits for each event a choice moves away from the
inference's own (its key tests and join tests are evidence the code alone does not see: a relation named by the same
value as its parent codes shorter merged, as one object, than as two; the prior keeps that evidence). A class left
unexplained is coded raw. Field names are never read: a key
is a path whose values name objects; two classes are one kind by their values alone.

Each kind of object's code is kept by what it holds (its classes and their keys), so a structure sampled again, or
one sharing kinds with another, costs nothing more. Standard library only."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..projinfer import score as sc
from ..projinfer.infer import scalar

DOUBT = 8.0                 # bits an event costs for each choice about it moved away from the inference's own
PENALTY = 8.0               # bits an object breaking a constraint costs (a structure's invariants, as a penalty)
OPTIONS = 6                 # keys a class may take at most (its chosen one and the none included)
UNTESTED = 2                # fields its key search tried and did not pass, offered still (the score decides)
EDGES = 200                 # pairs of classes whose joining is a choice, at most
FIELDS = 12                 # fields of a class coded at most (its commonest)
ON, OFF = "on", "off"


class Space:
    """The choices of one inference over one sample (``res``: ``infer``'s result; ``rows``, ``times``: the sample as
    ``infer`` read it; ``cls_of_row``: each row's class, as ``infer`` left it)."""

    def __init__(self, res: dict, rows: list[dict], times: list[float], cls_of_row: list, doubt: float = DOUBT):
        subj = res["subjects"]
        self.rows, self.times = rows, times
        by = defaultdict(list)
        for i, c in enumerate(cls_of_row):
            if c is not None and c in subj:
                by[c].append(i)
        self.classes = sorted(by)
        self.idx = {c: by[c] for c in self.classes}
        self.options: dict[str, list[str]] = {}
        self.default: dict[str, str] = {}
        for c in self.classes:
            s = subj[c]
            own = "+".join(s["key"])
            opts = [own]
            tried = s.get("tried") or []
            passed = sorted((x for x in tried if x.get("passed") and x["path"] != own),
                            key=lambda x: (-int(x.get("card") or 0), x["path"]))
            failed = sorted((x for x in tried if not x.get("passed") and x["path"] != own and not x.get("once")
                             and int(x.get("card") or 0) >= 2),
                            key=lambda x: (-int(x.get("card") or 0), x["path"]))[:UNTESTED]
            for x in passed + failed:
                if x["path"] not in opts and len(opts) < OPTIONS - 1:
                    opts.append(x["path"])
            opts.append("")
            self.options["k:" + c] = opts
            self.default["k:" + c] = own
        # the pairs: every kind infer found, as a star; and the pairs the join tests found beyond chance
        pairs = set()
        member = {}
        for g, cs in sorted((res.get("groups") or {}).items()):
            cs = sorted(c for c in cs if c in self.idx)
            for c in cs:
                member[c] = cs[0]
            for c in cs[1:]:
                pairs.add((cs[0], c))
        on = set(pairs)
        # (two kinds the inference found related, one living a life of its own beside the other's objects, stay two:
        # an invariant, however short their code merged, since one names the other by the same value)
        rel = {frozenset((member.get(r["from"]), member.get(r["to"]))) for r in res.get("relations") or []}
        for t in res.get("joins") or []:
            a, b = sorted((t.get("a"), t.get("b")))
            if a in self.idx and b in self.idx and a != b and member.get(a) != member.get(b) \
                    and frozenset((member.get(a), member.get(b))) not in rel:
                pairs.add((a, b))
        for a, b in sorted(pairs, key=lambda ab: (ab not in on, ab))[:EDGES]:
            d = f"j:{a}|{b}"
            self.options[d] = [ON, OFF]
            self.default[d] = ON if (a, b) in on else OFF
        self.decisions = sorted(self.options)
        self.vals = [None] * len(rows)
        have = {}
        for c in self.classes:
            cnt = Counter(f for i in self.idx[c][:: max(1, len(self.idx[c]) // 500)] for f in rows[i])
            have[c] = [f for f, _ in cnt.most_common() if f not in sc.SKIP][:FIELDS]
            for i in self.idx[c]:
                r = rows[i]
                v = {}
                for f in have[c]:
                    x = scalar(r.get(f))
                    if x is not None:
                        v[f] = str(x)
                self.vals[i] = v
        self.fields = have
        self.n_fields = len({f for fs in have.values() for f in fs})
        self.cache: dict = {}
        self.evaluations = 0
        self.doubt = doubt
        self.weight = {}                # the events a choice is about: its class's, or the smaller of its pair's
        for d in self.decisions:
            if d.startswith("k:"):
                self.weight[d] = len(self.idx[d[2:]])
            else:
                a, b = d[2:].split("|", 1)
                self.weight[d] = min(len(self.idx[a]), len(self.idx[b]))

    # ---- a structure

    def groups(self, s: dict) -> list[list[str]]:
        """The kinds of object a structure makes: its keyed classes joined by the pairs it turns on."""
        keyed = [c for c in self.classes if s.get("k:" + c, self.default["k:" + c])]
        up = {c: c for c in keyed}

        def find(x):
            while up[x] != x:
                up[x] = up[up[x]]
                x = up[x]
            return x
        for d in self.decisions:
            if d.startswith("j:") and s.get(d, self.default[d]) == ON:
                a, b = d[2:].split("|", 1)
                if a in up and b in up:
                    ra, rb = find(a), find(b)
                    if ra != rb:
                        up[max(ra, rb)] = min(ra, rb)
        out = defaultdict(list)
        for c in keyed:
            out[find(c)].append(c)
        return [sorted(cs) for _, cs in sorted(out.items())]

    def _kind(self, sig: tuple) -> float:
        """The bits one kind of object (``sig``: its ``(class, key)`` pairs; one pair with key ``""``: a class left
        unexplained) codes its events in, with its constraints' penalty."""
        got = self.cache.get(sig)
        if got is not None:
            return got
        stream = []
        fields: list[str] = []
        key_fields: set | None = None
        for c, opt in sig:
            parts = opt.split("+") if opt else []
            # (a key's fields are not coded again once the object is named: only those every class keys by, so that
            # naming a field a key in one class never frees it from its code in another)
            key_fields = set(parts) if key_fields is None else key_fields & set(parts)
            for f in self.fields[c]:
                if f not in fields:
                    fields.append(f)
            for i in self.idx[c]:
                obj = None
                if parts:
                    r = self.rows[i]
                    vs = [scalar(r.get(p)) for p in parts]
                    if all(v is not None for v in vs):
                        obj = tuple(str(v) for v in vs)
                stream.append((self.times[i], obj, c, None, self.vals[i]))
        r = sc.code(stream, key_fields=key_fields or (), fields=fields[:sc.FIELDS])
        bits = r["bits"] + PENALTY * sum((r.get("constraints") or {}).values())
        self.cache[sig] = bits
        return bits

    def bits(self, s: dict) -> float:
        """A structure's score: its prior and its kinds' codes, in bits (fewer is better)."""
        self.evaluations += 1
        gs = self.groups(s)
        total = 0.0
        keyed = set()
        named = 0
        for cs in gs:
            sig = tuple((c, s.get("k:" + c, self.default["k:" + c])) for c in cs)
            total += self._kind(sig)
            keyed |= set(cs)
            named += len({p for _, k in sig for p in k.split("+")})
        for c in self.classes:
            if c not in keyed:
                total += self._kind(((c, ""),))
        moved = sum(self.weight[d] for d in self.decisions if s.get(d, self.default[d]) != self.default[d])
        return (total + sc.prior(len(gs), len(keyed), named, len(keyed), len(self.classes), self.n_fields)
                + self.doubt * moved)

    def choose(self, s: dict) -> dict:
        """A structure as ``infer``'s ``choose``: each class's key, and the kinds of object."""
        return {"keys": {c: s.get("k:" + c, self.default["k:" + c]) for c in self.classes}, "groups": self.groups(s)}

    def fill(self, s: dict | None) -> dict:
        """A structure with every choice of this space: a choice it lacks (a class new since) as infer made it."""
        s = s or {}
        return {d: (s[d] if s.get(d) in self.options[d] else self.default[d]) for d in self.decisions}


def entropy(p: dict) -> float:
    """A choice's entropy, a share of its most (``log`` of its options): 0 decided, 1 not at all."""
    k = len(p)
    if k < 2:
        return 0.0
    h = -sum(x * math.log(x) for x in p.values() if x > 0)
    return h / math.log(k)
