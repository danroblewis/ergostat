"""Prototype methods for "which kind of object is this event about" (the templates modelling_knn, modelling_lvq and
modelling_nearest_centroid; docs/MODELLING_KNN.md, docs/MODELLING_LVQ.md, docs/MODELLING_NEAREST_CENTROID.md).

Each event is represented by a **signature** made of what its values are, never what its fields are called: each field
it has as an opaque identity (a hash of its path: its shape, the same whatever the field is called, and the same under
any renaming of every name), the classes of its values by depth (an id, a number, a word, a time, prose, a list), and
the template each message it carries is of (``templates.py``). Two events are near when their signatures share most
of their weight (a weighted Jaccard distance, 0 for the same, 1 for nothing shared).

Events of one family (source and type) are grouped into **kinds** by their nearness to prototypes. A kind is a label:
a teacher's (``p:CANDIDATE``: the validated materialization that took the event, ergostat's own expensive check standing in
for the iris models' species) or, before any teacher, the method's own (``k:N``: the first sight, a kind founded where
an event was near nothing known). The stage-1 classes of ``projinfer.infer`` are then made from the kinds
(``classer``): a family of one kind stays one class; a family of several is split by the field whose values tell its
kinds apart best (``AGREE`` of its events or more, a field the materialization language can match on), recursively, and
the key search, joins and lifecycle are projinfer's own, unchanged.

The three learners differ only in how a kind's prototypes are kept and learned (each a small, bounded step):

- ``KNN``: the dataset is the model. Examples (signatures with their kind) are checked by **Wilson editing** (an
  example whose nearest neighbours mostly disagree with its label is taken out: edited, a reviewable residual) and
  **condensed** (Hart: one the rest already get right is absorbed, one they get wrong is kept as a prototype). A kind
  is the vote of the ``k`` nearest stored examples.
- ``LVQ``: a few moving prototypes a kind. The nearest is **pulled** toward an event whose kind it says and **pushed**
  from one it mislabels (Kohonen's LVQ1), each by its own learning rate (OLVQ1's: ``lr0 / (1 + lr0 (pulls -
  pushes))``); an event near no prototype, or mislabelled ``grow-after`` visits running, **grows** a prototype (a new
  kind, or another of its kind, at most ``most`` a kind; past that it is suspect).
- ``Centroids``: a kind is the **fold** of its events (a count and a sum of their signatures), learned by adding an
  event and unlearned by adding it with the sign reversed. Each event's **implausibility** (its distance to its kind's
  centroid over the centroid's spread) and a labelled event's **suspicion** (its own kind's centroid's distance over
  the nearest other's) drive a data-quality loop: an event that fits no centroid is quarantined (and a group of them
  founds a new kind); a learned event whose label is implausible is unlearned, most suspicious first.

Standard library only. Deterministic given a seed: every order that matters is a seeded shuffle or a sort."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict

from .projinfer import infer as inf
from .projinfer import templates as tp

W_FIELD = 1.0            # a field the event has (its shape)
W_TEMPLATE = 2.0         # the template a message of it is of
W_CLASS = 0.25           # each value of a class at a depth
ENVELOPE = ("id", "time", "seq", "causedby", "source", "type")   # every event's own, or its family: never a kind's
MIN_PART = 5             # events a kind needs in a family before the family is split for it
AGREE = 0.8              # the share of a family's events a field's values must give the right kind to split by it
DEPTH = 3                # splits within splits at most
FIRST_SIGHT = 400        # events of a family seen at once when it is new (spread over its sample)
SIGS = 64                # features kept a prototype (the heaviest)
TEACH = 4000             # labelled events kept a teaching (the newest)
CHECKS = 400             # labelled predictions remembered for the error


def h(s: str) -> str:
    return hashlib.blake2b(s.encode(), digest_size=5).hexdigest()


def vclass(v) -> str:
    if isinstance(v, tuple):
        return "list"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "num"
    if isinstance(v, str):
        if inf.TIME_RE.match(v):
            return "time"
        if inf.NUM_RE.match(v):
            return "num"
        if any(c.isspace() for c in v):
            return "text"
        return "word" if inf.token_like(v) else "id"
    return "other"


def signature(row: dict) -> dict:
    """A flattened event's signature: its fields as opaque identities, its values' classes by depth, its templates."""
    s: dict = defaultdict(float)
    for p, v in row.items():
        if p in ENVELOPE:
            continue
        if tp.is_template(p):
            s["t:" + h(p) + ":" + str(v)] += W_TEMPLATE
            continue
        s["f:" + h(p.replace("[0]", "[]"))] = W_FIELD
        s[f"c:{inf.depth_of(p)}:{vclass(v)}"] += W_CLASS
    return {k: round(v, 4) for k, v in s.items()}


def skey(sig: dict) -> str:
    return json.dumps(sig, sort_keys=True)


def dist(a: dict, b: dict) -> float:
    """Weighted Jaccard distance: 0 the same, 1 nothing shared."""
    if not a and not b:
        return 0.0
    lo = hi = 0.0
    for k in a.keys() | b.keys():
        x, y = a.get(k, 0.0), b.get(k, 0.0)
        lo += min(x, y)
        hi += max(x, y)
    return 1.0 - lo / hi if hi > 0 else 1.0


def trim(sig: dict) -> dict:
    if len(sig) <= SIGS:
        return {k: round(v, 4) for k, v in sig.items() if v > 0.005}
    keep = sorted(sig.items(), key=lambda kv: (-kv[1], kv[0]))[:SIGS]
    return {k: round(v, 4) for k, v in keep if v > 0.005}


def taught(label: str | None) -> bool:
    return bool(label) and str(label).startswith("p:")


# ---------------------------------------------------------------------------------------------------------------
# The learners


class Learner:
    """The state (plain data, kept as JSON in the store) and the steps common to the three. ``cfg``: the template's
    settings (radius, k, ...); ``fams``: family -> its prototypes; ``next``: the next own kind's number."""

    method = "?"
    DEFAULTS: dict = {}

    def __init__(self, state: dict | None = None, cfg: dict | None = None):
        state = state or {}
        self.cfg = {**self.DEFAULTS, **{k: v for k, v in (cfg or {}).items() if v is not None}}
        self.fams: dict = state.get("fams") or {}
        self.next = int(state.get("next") or 1)
        self.step = int(state.get("step") or 0)
        self.checks: list = state.get("checks") or []          # [right 0/1] of the newest labelled predictions
        self.said: dict = state.get("said") or {}               # item -> [state, n] last recorded (hysteresis)

    def dump(self) -> dict:
        return {"method": self.method, "fams": self.fams, "next": self.next, "step": self.step,
                "checks": self.checks[-CHECKS:], "said": self.said}

    def rng(self, salt: str = "") -> random.Random:
        return random.Random(f"{self.cfg.get('seed', 0)}:{self.method}:{self.step}:{salt}")

    def new_kind(self) -> str:
        k = f"k:{self.next}"
        self.next += 1
        return k

    def known(self, fam: str) -> bool:
        return bool(self.fams.get(fam))

    def fam(self, fam: str) -> dict:
        raise NotImplementedError

    def predict(self, fam: str, sig: dict) -> tuple[str | None, float]:
        """The kind ``sig`` is of, and its distance to what says so (1.0 and None when nothing is known)."""
        raise NotImplementedError

    def learn(self, fam: str, items: list) -> dict:
        """One bounded step on ``items`` [(event id, signature, label or None)]: what it did, counted."""
        raise NotImplementedError

    def kinds(self, fam: str, sigs: list[dict]) -> list[str]:
        """Each signature's kind; ``?`` for one near nothing (farther than the radius from what says its kind)."""
        cache: dict = {}
        out = []
        r = float(self.cfg.get("radius", 0.3))
        for s in sigs:
            k = skey(s)
            if k not in cache:
                y, d = self.predict(fam, s)
                cache[k] = y if y is not None and d <= r else "?"
            out.append(cache[k])
        return out

    def check(self, fam: str, sig: dict, label: str) -> None:
        y, _ = self.predict(fam, sig)
        self.checks.append(1 if y == label else 0)
        del self.checks[:-CHECKS]

    def error(self) -> float:
        return round(1 - sum(self.checks) / len(self.checks), 4) if self.checks else 0.0

    def size(self) -> int:
        raise NotImplementedError

    def residual(self) -> int:
        raise NotImplementedError

    def objects(self) -> list[dict]:
        """Each prototype (and each event set aside) as an item of ergostat.prototype: {id, state, n, data}."""
        raise NotImplementedError


class KNN(Learner):
    """The dataset is the model: examples, Wilson-edited and condensed (Hart). A family's state: ``ex``, a list of
    {i: event id, s: signature, y: kind, st: new|stored|absorbed|edited}."""

    method = "knn"
    DEFAULTS = {"k": 1, "edit-k": 5, "radius": 0.3, "most": 300, "seed": 0}

    def fam(self, fam: str) -> dict:
        return self.fams.setdefault(fam, {"ex": []})

    def stored(self, fam: str) -> list[dict]:
        return [x for x in self.fams.get(fam, {}).get("ex", []) if x["st"] == "stored"]

    @staticmethod
    def nearest(pool: list[dict], sig: dict, k: int, skip=None, within: float | None = None) -> list:
        """The ``k`` nearest examples, each counted as many times as it was seen: [(distance, label, count)]."""
        out, n = [], 0
        for d, _, y, c in sorted((dist(sig, x["s"]), x["i"], x["y"], x.get("c", 1)) for x in pool if x is not skip):
            if n >= k or within is not None and d > within:
                break
            take = min(c, k - n)
            out.append((d, y, take))
            n += take
        return out

    def vote(self, pool: list[dict], sig: dict, k: int, skip=None) -> tuple[str | None, float]:
        near = self.nearest(pool, sig, max(1, k), skip)
        if not near:
            return None, 1.0
        votes: Counter = Counter()
        for _, y, c in near:
            votes[y] += c
        top = max(votes.values())
        y = next(y for _, y, _ in near if votes[y] == top)   # (a tie: the nearer's)
        return y, near[0][0]

    def predict(self, fam, sig):
        return self.vote(self.stored(fam), sig, int(self.cfg["k"]))

    def learn(self, fam, items):
        f = self.fam(fam)
        r = float(self.cfg["radius"])
        out = Counter()
        have = {(skey(x["s"]), x["y"]): x for x in f["ex"] if x["st"] in ("stored", "absorbed", "new")}
        for eid, sig, label in items:
            if label is None:
                y, d = self.vote([x for x in f["ex"] if x["st"] in ("stored", "new")], sig, int(self.cfg["k"]))
                if y is not None and d <= r:
                    out["explained"] += 1
                    continue                              # (explained: no example needed)
                label = self.new_kind()
                out["founded"] += 1
            else:
                self.check(fam, sig, label)
                for x in f["ex"]:                         # a first sight's example under the teacher's word: relabelled
                    if not taught(x["y"]) and x["st"] in ("stored", "absorbed") and dist(sig, x["s"]) <= r:
                        x["y"] = label
                        out["relabelled"] += 1
            same = have.get((skey(sig), label))
            if same is not None:                          # (seen before: one example, counted again)
                same["c"] = min(1000, same.get("c", 1) + 1)
                out["counted"] += 1
                continue
            x = {"i": eid, "s": trim(sig), "y": label, "st": "new", "c": 1}
            have[(skey(sig), label)] = x
            f["ex"].append(x)
            out["new"] += 1
        out.update(self.edit(fam))
        return dict(out)

    def edit(self, fam: str, most: int | None = None) -> Counter:
        """Wilson, then Hart, on the family's new examples (``most`` at most): an example whose ``edit-k`` nearest
        (within the radius) mostly disagree is edited out; one the stored set gets right without it is absorbed;
        else it is stored (a prototype)."""
        f = self.fam(fam)
        r, ek = float(self.cfg["radius"]), int(self.cfg["edit-k"])
        out = Counter()
        new = [x for x in f["ex"] if x["st"] == "new"]
        self.rng(fam).shuffle(new)
        pool = [x for x in f["ex"] if x["st"] in ("stored", "absorbed", "new")]
        for x in new[:most]:
            if taught(x["y"]):
                near = self.nearest(pool, x["s"], ek, skip=x, within=r)
                n = sum(c for _, _, c in near)
                other = sum(c for _, y, c in near if y != x["y"])
                if n >= 3 and other * 2 > n:
                    x["st"] = "edited"
                    x["why"] = f"{other} of its {n} nearest examples are of another kind"
                    out["edited"] += 1
                    continue
            y, _ = self.vote(self.stored(fam), x["s"], int(self.cfg["k"]))
            x["st"] = "absorbed" if y == x["y"] else "stored"
            out[x["st"]] += 1
        self.bound(fam)
        return out

    def bound(self, fam: str) -> None:
        f = self.fam(fam)
        most = int(self.cfg["most"])
        keep_absorbed = [x for x in f["ex"] if x["st"] == "absorbed"][-most:]
        ka = {id(x) for x in keep_absorbed}
        f["ex"] = [x for x in f["ex"] if x["st"] != "absorbed" or id(x) in ka]
        stored = [x for x in f["ex"] if x["st"] == "stored"]
        for x in stored[:max(0, len(stored) - most)]:
            x["st"] = "absorbed"                          # (the oldest past the bound: absorbed)
        edited = [x for x in f["ex"] if x["st"] == "edited"]
        drop = {id(x) for x in edited[:max(0, len(edited) - most)]}
        f["ex"] = [x for x in f["ex"] if id(x) not in drop]

    def promote(self, most: int = 50) -> int:
        """While the model is over its error: absorbed examples it now gets wrong put back as prototypes."""
        n = 0
        for fam in sorted(self.fams):
            for x in self.fams[fam]["ex"]:
                if n >= most:
                    return n
                if x["st"] == "absorbed":
                    y, _ = self.predict(fam, x["s"])
                    if y != x["y"]:
                        x["st"] = "stored"
                        n += 1
        return n

    def size(self):
        return sum(len(self.stored(f)) for f in self.fams)

    def waiting(self) -> int:
        return sum(1 for f in self.fams.values() for x in f["ex"] if x["st"] == "new")

    def residual(self):
        return sum(1 for f in self.fams.values() for x in f["ex"] if x["st"] == "edited")

    def objects(self):
        out = []
        for fam, f in self.fams.items():
            for x in f["ex"]:
                if x["st"] in ("stored", "absorbed", "edited"):
                    out.append({"id": h(f"{fam}|{x['i']}|{x['y']}"), "state": x["st"], "n": 1,
                                "data": {"family": fam, "kind": x["y"], "event": x["i"], "why": x.get("why")}})
        return out


class LVQ(Learner):
    """Moving prototypes, pulled and pushed (LVQ1, each its own OLVQ1 rate), grown where events stay unexplained. A
    family's state: ``P``, a list of {id, w: weights, y: kind, pu: pulls, ps: pushes, n: wins}; ``stuck``: event id ->
    [signature, label, wrong visits running]; ``suspect``: event ids set aside (its kind full)."""

    method = "lvq"
    DEFAULTS = {"lr0": 0.3, "grow-after": 3, "most": 4, "radius": 0.3, "seed": 0, "cap": 64}

    def fam(self, fam):
        return self.fams.setdefault(fam, {"P": [], "stuck": {}, "suspect": []})

    def lr(self, p: dict) -> float:
        lr0 = float(self.cfg["lr0"])
        d = 1 + lr0 * (p["pu"] - p["ps"])
        return lr0 if d <= 1 else max(0.01, lr0 / d)

    def nearest(self, fam, sig, label=None):
        best = None
        for p in self.fams.get(fam, {}).get("P", []):
            if label is not None and p["y"] != label:
                continue
            d = dist(sig, p["w"])
            if best is None or (d, p["id"]) < (best[0], best[1]["id"]):
                best = (d, p)
        return best

    def predict(self, fam, sig):
        got = self.nearest(fam, sig)
        return (got[1]["y"], got[0]) if got else (None, 1.0)

    def seed(self, fam, sig, label) -> dict:
        f = self.fam(fam)
        p = {"id": h(f"{fam}|{label}|{len(f['P'])}|{self.step}"), "w": trim(sig), "y": label, "pu": 0, "ps": 0, "n": 1}
        f["P"].append(p)
        return p

    def move(self, p: dict, sig: dict, sign: int) -> None:
        a = self.lr(p)
        w = p["w"]
        for k in w.keys() | sig.keys():
            x, y = sig.get(k, 0.0), w.get(k, 0.0)
            w[k] = max(0.0, y + sign * a * (x - y))
        p["w"] = trim(w)
        if sign > 0:
            p["pu"] += 1
        else:
            p["ps"] += 1

    def learn(self, fam, items):
        f = self.fam(fam)
        r, cap = float(self.cfg["radius"]), int(self.cfg["cap"])
        out = Counter()
        for eid, sig, label in items:
            got = self.nearest(fam, sig)
            if label is None:                              # unsupervised: the winner pulled, or a kind grown
                if got and got[0] <= r:
                    self.move(got[1], sig, +1)
                    got[1]["n"] += 1
                    out["pulled"] += 1
                elif len(f["P"]) < cap:
                    self.seed(fam, sig, self.new_kind())
                    out["grown"] += 1
                continue
            self.check(fam, sig, label)
            if not any(p["y"] == label for p in f["P"]):
                if got and got[0] <= r and not taught(got[1]["y"]):
                    got[1]["y"] = label                    # a first sight's prototype takes the teacher's word
                    self.move(got[1], sig, +1)
                    out["relabelled"] += 1
                elif len(f["P"]) < cap:
                    self.seed(fam, sig, label)
                    out["grown"] += 1
                continue
            d, p = got
            p["n"] += 1
            if p["y"] == label:
                self.move(p, sig, +1)
                f["stuck"].pop(eid, None)
                out["pulled"] += 1
            else:
                self.move(p, sig, -1)
                s = f["stuck"].setdefault(eid, [trim(sig), label, 0])
                s[2] += 1
                out["pushed"] += 1
        if len(f["stuck"]) > 2000:
            for k in sorted(f["stuck"])[:len(f["stuck"]) - 2000]:
                f["stuck"].pop(k)
        return dict(out)

    def grow(self, most_steps: int = 50) -> Counter:
        """Each event wrong ``grow-after`` visits running: a prototype of its kind grown at it, or, its kind at
        ``most``, set aside as suspect."""
        out = Counter()
        g, most = int(self.cfg["grow-after"]), int(self.cfg["most"])
        for fam in sorted(self.fams):
            f = self.fams[fam]
            for eid in sorted(f["stuck"]):
                if out["grown"] + out["suspect"] >= most_steps:
                    return out
                sig, label, n = f["stuck"][eid]
                if n < g:
                    continue
                f["stuck"].pop(eid)
                if sum(1 for p in f["P"] if p["y"] == label) < most and len(f["P"]) < int(self.cfg["cap"]):
                    self.seed(fam, sig, label)
                    out["grown"] += 1
                else:
                    f["suspect"] = (f["suspect"] + [eid])[-500:]
                    out["suspect"] += 1
        return out

    def stuck(self) -> int:
        g = int(self.cfg["grow-after"])
        return sum(1 for f in self.fams.values() for s in f["stuck"].values() if s[2] >= g)

    def size(self):
        return sum(len(f["P"]) for f in self.fams.values())

    def residual(self):
        return sum(len(f["suspect"]) for f in self.fams.values())

    def objects(self):
        out = []
        for fam, f in self.fams.items():
            for p in f["P"]:
                out.append({"id": p["id"], "state": "stored", "n": p["n"],
                            "data": {"family": fam, "kind": p["y"], "events": p["n"], "pulls": p["pu"],
                                     "pushes": p["ps"], "rate": round(self.lr(p), 4)}})
            for eid in f["suspect"]:
                out.append({"id": h(f"{fam}|suspect|{eid}"), "state": "suspect", "n": 1,
                            "data": {"family": fam, "event": eid,
                                     "why": "wrong on every visit and its kind has as many prototypes as it may"}})
        return out


class Centroids(Learner):
    """Each kind the fold of its events: {id, y, n, sum: weights summed, dsum: distances summed at learning}. Learned
    by adding (+1) and unlearned by the same fold with the sign reversed (-1). A family's state: ``C`` the centroids,
    ``L`` the labelled events learned (event id -> [signature, centroid id]: what may be unlearned), ``Q`` the
    quarantined (event id -> [signature, label, why])."""

    method = "nearest_centroid"
    DEFAULTS = {"suspicion": 2.0, "novelty": 3.0, "radius": 0.3, "seed": 0, "cap": 64}

    def fam(self, fam):
        return self.fams.setdefault(fam, {"C": [], "L": {}, "Q": {}})

    @staticmethod
    def mean(c: dict) -> dict:
        n = max(1, c["n"])
        return {k: v / n for k, v in c["sum"].items()}

    def spread(self, c: dict) -> float:
        return max(0.05, c["dsum"] / c["n"]) if c["n"] >= 3 else float(self.cfg["radius"])

    def fold(self, c: dict, sig: dict, sign: int) -> None:
        d = dist(sig, self.mean(c)) if c["n"] > 0 else 0.0
        for k, v in sig.items():
            c["sum"][k] = round(c["sum"].get(k, 0.0) + sign * v, 4)
            if c["sum"][k] <= 0.005:
                c["sum"].pop(k)
        c["n"] += sign
        c["dsum"] = max(0.0, c["dsum"] + sign * d)
        if len(c["sum"]) > 4 * SIGS:                       # (bounded: the lightest features of a big fold dropped)
            c["sum"] = dict(sorted(c["sum"].items(), key=lambda kv: (-kv[1], kv[0]))[:2 * SIGS])

    def found(self, fam, label, sigs: list[dict]) -> dict:
        f = self.fam(fam)
        c = {"id": h(f"{fam}|{label}|{len(f['C'])}|{self.step}"), "y": label, "n": 0, "sum": {}, "dsum": 0.0}
        f["C"].append(c)
        for s in sigs:
            self.fold(c, s, +1)
        return c

    def ranked(self, fam, sig) -> list:
        return sorted(((dist(sig, self.mean(c)), c["id"], c) for c in self.fams.get(fam, {}).get("C", []) if c["n"] > 0),
                      key=lambda t: (t[0], t[1]))

    def predict(self, fam, sig):
        r = self.ranked(fam, sig)
        return (r[0][2]["y"], r[0][0]) if r else (None, 1.0)

    def implausibility(self, fam, sig) -> float:
        r = self.ranked(fam, sig)
        return r[0][0] / self.spread(r[0][2]) if r else float("inf")

    def suspicion(self, fam, sig, label) -> float:
        """Its own kind's centroid's distance over the nearest other kind's (over 1: another kind fits it better)."""
        r = self.ranked(fam, sig)
        own = [d for d, _, c in r if c["y"] == label]
        other = [d for d, _, c in r if c["y"] != label]
        if not own or not other:
            return 0.0
        return own[0] / max(1e-6, other[0])

    def learn(self, fam, items):
        f = self.fam(fam)
        rad, nov = float(self.cfg["radius"]), float(self.cfg["novelty"])
        out = Counter()
        for eid, sig, label in items:
            r = self.ranked(fam, sig)
            if label is None:
                if not r:
                    self.found(fam, self.new_kind(), [sig])
                    out["founded"] += 1
                elif r[0][0] <= rad or r[0][2]["n"] >= 3 and r[0][0] / self.spread(r[0][2]) <= nov:
                    self.fold(r[0][2], sig, +1)
                    out["learned"] += 1
                else:
                    f["Q"][eid] = [trim(sig), None, f"fits no kind: implausibility {r[0][0] / self.spread(r[0][2]):.1f}"]
                    out["quarantined"] += 1
                continue
            self.check(fam, sig, label)
            own = next((c for _, _, c in r if c["y"] == label), None)
            if own is None:
                if r and r[0][0] <= rad and not taught(r[0][2]["y"]):
                    r[0][2]["y"] = label                     # a first sight's centroid takes the teacher's word
                    own = r[0][2]
                    out["relabelled"] += 1
                elif len(f["C"]) < int(self.cfg["cap"]):
                    own = self.found(fam, label, [])
                    out["founded"] += 1
                else:
                    continue
            if eid in f["L"]:
                continue                                     # (learned once: a fold never counts an event twice)
            self.fold(own, sig, +1)
            f["L"][eid] = [trim(sig), own["id"]]
            out["learned"] += 1
        if len(f["L"]) > 3000:
            for k in sorted(f["L"])[:len(f["L"]) - 3000]:
                f["L"].pop(k)
        if out["quarantined"]:
            out.update(self.found_loose(fam))
        return dict(out)

    def implausible(self) -> list:
        """The learned labelled events whose label is implausible (suspicion over the setting), most suspicious first:
        [(suspicion, family, event id)]."""
        s = float(self.cfg["suspicion"])
        out = []
        for fam in sorted(self.fams):
            f = self.fams[fam]
            cid = {c["id"]: c for c in f["C"]}
            for eid, (sig, c) in f["L"].items():
                if c in cid:
                    q = self.suspicion(fam, sig, cid[c]["y"])
                    if q > s:
                        out.append((round(q, 3), fam, eid))
        return sorted(out, key=lambda t: (-t[0], t[1], t[2]))

    def quarantine(self, most: int = 1) -> Counter:
        """The most implausible learned events unlearned (the fold with its sign reversed) and quarantined; then each
        family's quarantined events that fit no kind but are near each other found a kind of their own."""
        out = Counter()
        for q, fam, eid in self.implausible()[:most]:
            f = self.fams[fam]
            sig, c = f["L"].pop(eid)
            cen = next((x for x in f["C"] if x["id"] == c), None)
            if cen is not None:
                self.fold(cen, sig, -1)
                f["Q"][eid] = [sig, cen["y"], f"its label is implausible: suspicion {q} (another kind's centroid is "
                                              f"{q:.1f} times nearer)"]
                out["unlearned"] += 1
        for fam in sorted(self.fams):
            out.update(self.found_loose(fam))
        for f in self.fams.values():
            f["C"] = [c for c in f["C"] if c["n"] > 0]
        return out

    def found_loose(self, fam: str) -> Counter:
        """The family's quarantined events that fit no kind but are near each other (MIN_PART or more within the
        radius of one): a kind founded from them, and they leave the quarantine."""
        out = Counter()
        rad = float(self.cfg["radius"])
        f = self.fams[fam]
        loose = sorted((eid, x[0]) for eid, x in f["Q"].items() if x[1] is None)
        while len(loose) >= MIN_PART:
            seed_sig = loose[0][1]
            near = [(eid, s) for eid, s in loose if dist(s, seed_sig) <= rad]
            if len(near) < MIN_PART:
                loose = loose[1:]
                continue
            self.found(fam, self.new_kind(), [s for _, s in near])
            for eid, _ in near:
                f["Q"].pop(eid)
            out["founded"] += 1
            taken = {e for e, _ in near}
            loose = [x for x in loose if x[0] not in taken]
        if len(f["Q"]) > 500:
            for k in sorted(f["Q"])[:len(f["Q"]) - 500]:
                f["Q"].pop(k)
        return out

    def size(self):
        return sum(1 for f in self.fams.values() for c in f["C"] if c["n"] > 0)

    def residual(self):
        return sum(len(f["Q"]) for f in self.fams.values())

    def objects(self):
        out = []
        for fam, f in self.fams.items():
            for c in f["C"]:
                out.append({"id": c["id"], "state": "stored", "n": c["n"],
                            "data": {"family": fam, "kind": c["y"], "events": c["n"],
                                     "spread": round(self.spread(c), 4)}})
            for eid, (_, label, why) in f["Q"].items():
                out.append({"id": h(f"{fam}|q|{eid}"), "state": "quarantined", "n": 1,
                            "data": {"family": fam, "kind": label, "event": eid, "why": why}})
        return out


LEARNERS = {"knn": KNN, "lvq": LVQ, "nearest_centroid": Centroids}


def learner(method: str, state: dict | None = None, cfg: dict | None = None) -> Learner:
    return LEARNERS[method](state, cfg)


# ---------------------------------------------------------------------------------------------------------------
# The stage-1 classes from the kinds


def agreement(rows: list[dict], idx: list[int], kind: dict, p: str) -> tuple[float, int]:
    """How well field ``p``'s values give the kinds of ``idx`` (the share of events in their value's commonest kind),
    and how many kinds its values' commonest are."""
    by = defaultdict(Counter)
    for i in idx:
        by[rows[i].get(p)][kind[i]] += 1
    right = sum(c.most_common(1)[0][1] for c in by.values())
    return right / max(1, len(idx)), len({c.most_common(1)[0][0] for c in by.values()})


def split_by_kinds(rows: list[dict], idx: list[int], kind: dict, depth: int = 0,
                   agree: float = AGREE) -> list[tuple[tuple, list[int]]]:
    """``idx`` split by the field whose values tell its kinds apart best (as ``infer.split_classes`` splits by the field
    that best explains shapes), recursively; one class when it holds one kind (MIN_PART events or more a kind)."""
    kinds = Counter(kind[i] for i in idx)
    big = [k for k, c in kinds.items() if c >= MIN_PART]
    if depth >= DEPTH or len(big) < 2 or len(idx) < 2 * MIN_PART:
        return [((), idx)]
    n = len(idx)
    present = Counter(p for i in idx for p in rows[i])
    best = None
    for p, c in sorted(present.items()):
        if c < 0.9 * n or "[]" in p or p in ENVELOPE:
            continue
        vals = Counter(rows[i].get(p) for i in idx)
        if not 2 <= len(vals) <= 25 or not all(v is None or inf.token_like(v) for v in vals):
            continue
        if len({v for v, k in vals.items() if k >= MIN_PART}) < 2:
            continue
        a, sep = agreement(rows, idx, kind, p)
        if sep < 2 or a < agree:
            continue
        rank = (-round(a, 6), len(vals), inf.depth_of(p), inf.fingerprint(vals))
        if best is None or rank < best[0]:
            best = (rank, p)
    if best is None:
        return [((), idx)]
    p = best[1]
    cnt = Counter(rows[i].get(p) for i in idx)
    parts = defaultdict(list)
    for i in idx:
        v = rows[i].get(p)
        parts[v if cnt[v] >= MIN_PART else "(other)"].append(i)
    out = []
    for v, sub in parts.items():
        for label, ss in split_by_kinds(rows, sub, kind, depth + 1, agree):
            out.append((((p, v),) + label, ss))
    return out


def classer(lr: Learner, agree: float = AGREE, said: dict | None = None):
    """A stand-in for ``infer.classes``: each family's events by their kinds (a family new to the learner seen at first
    sight, unsupervised, a spread of FIRST_SIGHT of its events), split by the field that tells the kinds apart.
    ``said``: filled with what was done, per family."""
    def classes(rows: list[dict]) -> dict[str, list[int]]:
        top = defaultdict(list)
        for i, r in enumerate(rows):
            top[(r.get("source"), r.get("type"))].append(i)
        out = {}
        for (src, typ), idx in sorted(top.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
            fam = f"{src}/{typ}"
            sigs = {i: signature(rows[i]) for i in idx}
            if not lr.known(fam):
                lr.learn(fam, [(rows[i].get("id"), sigs[i], None) for i in inf.spread(idx, FIRST_SIGHT)])
            ks = dict(zip(idx, lr.kinds(fam, [sigs[i] for i in idx])))
            parts = split_by_kinds(rows, idx, ks, agree=agree)
            if said is not None:
                said[fam] = {"kinds": len(set(ks.values())), "classes": len(parts)}
            for label, ss in parts:
                name = f"{src}/{typ}" + "".join(f"[{p.split('.')[-1]}={v}]" for p, v in label)
                out[name] = ss
                inf.LABELS[name] = (f"{src}/{typ}", label)
                inf.FAM_ST[f"{src}/{typ}"] = (src, typ)
        return out
    return classes


def rows_of(evs: list[dict], msgs: dict) -> list[dict]:
    from .projinfer import flat
    return [tp.derive(flat.flatten(e), msgs) for e in evs]


def family_of(row: dict) -> str:
    return f"{row.get('source')}/{row.get('type')}"
