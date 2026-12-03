"""Ensembles of weak structural rules that vote (the modelling_adaboost and modelling_random_forest templates): a
learning strategy over modelling2's inference (``numbers/projinfer``), not a second inference. Standard library only.

**The decision voted on.** Of the fields of a class of events that pass the key search's tests (``infer.subject``),
which one names the class's objects. modelling2 takes the one of most values its family agreed on (``infer.pick``); an
ensemble may trade it for another, through ``infer.KEY_VOTE`` (None, modelling2's own: off).

**An example** is one (class, field) of a key search: its *features* are value-only numbers from the key search's own
measures (``features``: how many values, how often they recur, how well its groups agree on the class's other fields
against chance, how long its values live, at what cadence they recur, ...); never the field's name or the class's.

**The teacher** (no answer key at runtime): ergostat's own expensive check, the Bayesian object-ness evidence
(``score.evidence`` and ``score.objectness``: lives bounded, attributes determined, the same in each window, each
against the same events shuffled), as ``infer.by_evidence`` reads it: +1 when the field's objects show more than
``infer.KEY_CHANCE`` bits of evidence, -1 when not, 0 when it cannot tell (its objects mostly one event each). The
ensemble learns a cheap model of what the teacher would say, and the teacher is spent only where the ensemble is
unsure (its margin under ``margin``), at most a budget a run.

**The weak rules** are decision stumps on one feature (``fit_stump``) and shallow CART trees on bootstrap samples
with random feature subsets (``grow_tree``). ``Boost`` is discrete AdaBoost (SAMME with two classes): each round the
stump of least boosting weight on its mistakes, its vote ``alpha = rate * ln((1 - err) / err)``; an example's log
weight is a fold over the stumps (the alpha of each it got wrong), never stored; it stops at its goal (training error
at or under the target), its budget (rounds since the labelled data last changed) or stuck (no stump better than
chance); new labels reset the budget. ``Forest`` grows trees two at a time while its out-of-bag error is over its goal,
too few trees stand, or the error still falls (the plateau detector); full, it retires its oldest trees whose bootstrap
predates a quarter of the data, so the forest follows drift.

**The vote** (``Voter``, installed as ``infer.KEY_VOTE`` for one key search): each candidate's score is the teacher's
label when it has one, else the ensemble's margin in [-1, 1]; modelling2's choice is kept unless the ensemble (or the
teacher) says it is not objects by ``margin`` or more and another candidate says it is by as much."""

from __future__ import annotations

import hashlib
import math
import random

FEATURES = ("log-values", "values-share", "recur", "multi-share", "agree", "agree-chance", "gain", "lifetime",
            "lifetime-seen", "cadence", "log-reach", "depth", "numeric", "vacuous", "log-per-object", "values-rel")
EXAMPLES = 1500             # examples kept at most (the oldest unlabelled dropped first, then the oldest)
LEAST = 6                   # labelled examples before an ensemble is fitted (and of each class: 2)
THRESHOLDS = 24             # a feature's cut points tried at most (its quantiles)


def hid(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _num(v, none: float = -1.0) -> float:
    return none if v is None else float(v)


def features(c: dict, pool: list[dict]) -> list[float]:
    """A key candidate's value-only features (``infer.subject``'s measures of it), in ``FEATURES`` order."""
    card = max(1, int(c.get("card") or 1))
    rows = max(1, int(c.get("rows") or card))
    most = max([int(x.get("card") or 1) for x in pool] or [card])
    return [math.log2(1 + card), card / rows, _num(c.get("rec"), 0.0), int(c.get("multi") or 0) / card,
            _num(c.get("det"), 0.0), _num(c.get("base"), 0.0), _num(c.get("gain"), 0.0), _num(c.get("lifetime")),
            _num(c.get("lifetime_seen")), _num(c.get("cadence"), 0.0), math.log2(1 + _num(c.get("reach"), 0.0)),
            float(c.get("depth") or 0), float(bool(c.get("numeric"))), float(bool(c.get("vacuous"))),
            math.log2(rows / card), card / most]


def teacher(rows, times, idx, path: str) -> tuple[int, float | None]:
    """The expensive check's verdict on ``path`` as the key of class ``idx``: (+1 objects, -1 not, 0 cannot tell),
    and its bits (``infer.by_evidence``'s: the life, fd and stab parts of the object-ness log-odds)."""
    from .projinfer import infer as inf
    from .projinfer import score as sc
    st = []
    vals = {}
    for i in idx:
        v = rows[i].get(path)
        if v is None:
            continue
        if i not in vals:
            vals[i] = {k: str(x) for k, x in rows[i].items() if not isinstance(x, tuple)}
        st.append((times[i], str(inf.scalar(v)), "", None, vals[i]))
    ev = sc.evidence(st, {path})
    ob = sc.objectness(ev, None)
    if ob is None or (ev.get("multi") or 0) < 0.5 * max(1, ev.get("objects") or 0):
        return 0, None
    bits = sum(ob["parts"][k] for k in ("life", "fd", "stab"))
    return (1 if bits > inf.KEY_CHANCE else -1), round(bits, 3)


# ---- the examples


def labelled(examples: dict) -> list[tuple[str, list[float], int]]:
    return [(k, x["x"], x["y"]) for k, x in sorted(examples.items()) if x.get("y") in (1, -1)]


def bound(examples: dict, most: int = EXAMPLES) -> None:
    """At most ``most`` examples: the oldest unlabelled (and untellable) dropped first, then the oldest."""
    if len(examples) <= most:
        return
    order = sorted(examples, key=lambda k: (examples[k].get("y") in (1, -1), examples[k].get("seen", 0), k))
    for k in order[: len(examples) - most]:
        del examples[k]


def balanced(ys: list[int]) -> bool:
    return len(ys) >= LEAST and sum(1 for y in ys if y > 0) >= 2 and sum(1 for y in ys if y < 0) >= 2


# ---- stumps and AdaBoost


def _cuts(vals: list[float]) -> list[float]:
    u = sorted(set(vals))
    if len(u) < 2:
        return []
    mids = [(a + b) / 2 for a, b in zip(u, u[1:])]
    if len(mids) <= THRESHOLDS:
        return mids
    return sorted({mids[k * (len(mids) - 1) // (THRESHOLDS - 1)] for k in range(THRESHOLDS)})


def stump_vote(s: dict, x: list[float]) -> int:
    return s["pol"] if x[s["f"]] > s["t"] else -s["pol"]


def fit_stump(X: list, y: list[int], w: list[float], feats=None) -> dict | None:
    """The stump (feature, cut, polarity) of least weighted error; ties by the lower feature, then the lower cut."""
    tot = sum(w) or 1.0
    best = None
    for f in feats if feats is not None else range(len(X[0])):
        col = [x[f] for x in X]
        for t in _cuts(col):
            above = sum(wi for xi, yi, wi in zip(col, y, w) if (xi > t) != (yi > 0))   # pol +1: >t votes +1
            e = above / tot
            for pol, err in ((1, e), (-1, 1 - e)):
                if best is None or err < best["err"] - 1e-12:
                    best = {"f": f, "t": t, "pol": pol, "err": err}
    return best


def boost_score(stumps: list, x: list[float]) -> float:
    """The alpha-weighted vote, in [-1, 1] (0 with no stumps)."""
    tot = sum(s["alpha"] for s in stumps)
    return sum(s["alpha"] * stump_vote(s, x) for s in stumps) / tot if tot > 0 else 0.0


def log_weight(stumps: list, x: list[float], y: int) -> float:
    """An example's boosting log weight, a fold over the stumps: the alpha of each that got it wrong."""
    return sum(s["alpha"] for s in stumps if stump_vote(s, x) != y)


def error(score, data: list) -> float:
    """The share of the labelled examples the ensemble gets wrong (a score of 0 counts as wrong)."""
    if not data:
        return 1.0
    return sum(1 for _, x, y in data if score(x) * y <= 0) / len(data)


class Boost:
    """Discrete AdaBoost over the examples, its state a plain dict (kept in the store's meta)."""

    def __init__(self, state: dict | None = None):
        self.s = state or {}
        self.s.setdefault("stumps", [])
        self.s.setdefault("since", 0)            # rounds since the labelled data last changed (the budget)
        self.s.setdefault("data", 0)             # the labelled examples when they last changed
        self.s.setdefault("state", "waiting")

    def score(self, x: list[float]) -> float:
        return boost_score(self.s["stumps"], x)

    def run(self, examples: dict, rounds: int = 40, target: float = 0.05, rate: float = 1.0, most: int = 5) -> dict:
        """At most ``most`` rounds now, each the stump of least boosting weight on its mistakes, until the training
        error is at or under ``target`` (goal), ``rounds`` rounds have run since the data changed (budget: spent), or
        no stump beats chance (stuck)."""
        data = labelled(examples)
        if len(data) != self.s["data"]:
            self.s["data"], self.s["since"] = len(data), 0          # new labels: the budget again, stuck no more
            if self.s["state"] in ("spent", "stuck"):
                self.s["state"] = "ready"
        ys = [y for _, _, y in data]
        out = {"rounds": 0, "examples": len(data)}
        if not balanced(ys):
            self.s["state"] = "waiting"
            out["error"] = error(self.score, data) if data else None
            return {**out, "state": "waiting"}
        X = [x for _, x, _ in data]
        for _ in range(most):
            err_now = error(self.score, data)
            if err_now <= target:
                self.s["state"] = "fit"
                break
            if self.s["since"] >= rounds:
                self.s["state"] = "spent"
                break
            lw = [log_weight(self.s["stumps"], x, y) for _, x, y in data]
            top = max(lw)
            w = [math.exp(v - top) for v in lw]                      # (normalising drops out of err and the vote)
            st = fit_stump(X, ys, w)
            if st is None or st["err"] >= 0.5 - 1e-9:
                self.s["state"] = "stuck"
                break
            e = min(max(st["err"], 1e-6), 1 - 1e-6)
            st["alpha"] = round(rate * math.log((1 - e) / e), 6)
            st["err"] = round(st["err"], 6)
            st["round"] = len(self.s["stumps"]) + 1
            self.s["stumps"].append(st)
            self.s["since"] += 1
            self.s["state"] = "boosting"
            out["rounds"] += 1
        else:
            if error(self.score, data) <= target:
                self.s["state"] = "fit"
        out["error"] = round(error(self.score, data), 6)
        lw = [log_weight(self.s["stumps"], x, y) for _, x, y in data]
        if lw:
            top = max(lw)
            w = [math.exp(v - top) for v in lw]
            mean = sum(w) / len(w)
            heavy = [v for v in w if v > 5 * mean]
            out["heavy"] = len(heavy)
            out["heavy_share"] = round(sum(heavy) / max(1e-12, sum(w)), 4)
        return {**out, "state": self.s["state"], "stumps": len(self.s["stumps"])}


# ---- trees and the random forest


def _gini(pos: float, n: float) -> float:
    if n <= 0:
        return 0.0
    p = pos / n
    return 2 * p * (1 - p)


def grow_tree(X: list, y: list[int], rng: random.Random, depth: int = 3, mtry: int = 4, least: int = 2) -> dict:
    """A CART tree (Gini impurity) of at most ``depth`` levels, each split choosing among ``mtry`` features drawn at
    random; a leaf the share of its examples labelled +1."""
    n = len(y)
    pos = sum(1 for v in y if v > 0)
    if depth <= 0 or n < 2 * least or pos in (0, n):
        return {"p": round(pos / n, 4) if n else 0.5}
    feats = rng.sample(range(len(X[0])), min(mtry, len(X[0])))
    best = None
    parent = _gini(pos, n)
    for f in sorted(feats):
        col = [x[f] for x in X]
        for t in _cuts(col):
            ln = lp = 0
            for xi, yi in zip(col, y):
                if xi <= t:
                    ln += 1
                    lp += yi > 0
            rn, rp = n - ln, pos - lp
            if ln < least or rn < least:
                continue
            g = parent - (ln / n) * _gini(lp, ln) - (rn / n) * _gini(rp, rn)
            if best is None or g > best[0] + 1e-12:
                best = (g, f, t)
    if best is None or best[0] <= 1e-9:
        return {"p": round(pos / n, 4)}
    _, f, t = best
    L = [i for i in range(n) if X[i][f] <= t]
    R = [i for i in range(n) if X[i][f] > t]
    return {"f": f, "t": t, "l": grow_tree([X[i] for i in L], [y[i] for i in L], rng, depth - 1, mtry, least),
            "r": grow_tree([X[i] for i in R], [y[i] for i in R], rng, depth - 1, mtry, least)}


def tree_p(node: dict, x: list[float]) -> float:
    while "p" not in node:
        node = node["l"] if x[node["f"]] <= node["t"] else node["r"]
    return node["p"]


class Forest:
    """A random forest over the examples, its state a plain dict (kept in the store's meta)."""

    def __init__(self, state: dict | None = None, seed: int = 0):
        self.s = state or {}
        self.s.setdefault("trees", [])
        self.s.setdefault("planted", 0)
        self.s.setdefault("retired", 0)
        self.s.setdefault("history", [])          # the out-of-bag error after each planting
        self.s.setdefault("state", "waiting")
        self.seed = seed

    def score(self, x: list[float]) -> float:
        ts = self.s["trees"]
        return (2 * sum(tree_p(t["nodes"], x) for t in ts) / len(ts) - 1) if ts else 0.0

    def oob(self, data: list) -> tuple[float, int]:
        """The out-of-bag error: each labelled example voted on by the trees whose bootstrap left it out (one with no
        such vote counts as wrong: a forest too small is not flattered), and how many had a vote."""
        if not data:
            return 1.0, 0
        bags = [set(t["bag"]) for t in self.s["trees"]]
        wrong = voted = 0
        for k, x, y in data:
            ps = [tree_p(t["nodes"], x) for t, b in zip(self.s["trees"], bags) if k not in b]
            if ps:
                voted += 1
            if not ps or (2 * sum(ps) / len(ps) - 1) * y <= 0:
                wrong += 1
        return wrong / len(data), voted

    def plant(self, data: list, depth: int, mtry: int) -> dict:
        n = self.s["planted"]
        rng = random.Random(hid(self.seed, "tree", n))
        bag = [data[rng.randrange(len(data))] for _ in range(len(data))]
        tree = grow_tree([x for _, x, _ in bag], [y for _, _, y in bag], rng, depth, mtry)
        t = {"id": f"t{n + 1:04d}", "nodes": tree, "bag": sorted({k for k, _, _ in bag}), "data": len(data)}
        self.s["trees"].append(t)
        self.s["planted"] = n + 1
        return t

    def run(self, examples: dict, trees: int = 60, least: int = 15, target: float = 0.1, plateau: float = 0.01,
            window: int = 4, depth: int = 3, mtry: int | None = None, most: int = 2) -> dict:
        """At most ``most`` trees planted now, while fewer than ``least`` stand, the out-of-bag error is over
        ``target``, or it fell more than ``plateau`` over the last ``window`` plantings (still helping); at ``trees``
        the forest is full: its oldest tree retired for each planted only when its bootstrap predates a quarter of the
        labelled data (drift), else it stops."""
        data = labelled(examples)
        ys = [y for _, _, y in data]
        known = {k for k, _, _ in data}
        gone = [t for t in self.s["trees"] if not set(t["bag"]) & known]
        for t in gone:                                           # (its examples all dropped: it learned nothing kept)
            self.s["trees"].remove(t)
            self.s["retired"] += 1
        out = {"planted": 0, "retired": len(gone), "examples": len(data)}
        if not balanced(ys):
            self.s["state"] = "waiting"
            return {**out, "state": "waiting", "trees": len(self.s["trees"]), "error": None}
        mtry = mtry or max(1, round(math.sqrt(len(data[0][1]))))
        err, _ = self.oob(data)
        for _ in range(most):
            h = self.s["history"]
            helping = len(h) > window and h[-window - 1] - err > plateau
            need = len(self.s["trees"]) < least or err > target or helping
            if not need:
                self.s["state"] = "rested"
                break
            if len(self.s["trees"]) >= trees:
                stale = [t for t in self.s["trees"] if len(data) >= 1.25 * max(1, t["data"])]
                if not stale:
                    self.s["state"] = "full"
                    break
                self.s["trees"].remove(stale[0])                # the oldest of those grown on old data
                self.s["retired"] += 1
                out["retired"] += 1
            self.plant(data, depth, mtry)
            out["planted"] += 1
            err, _ = self.oob(data)
            self.s["history"] = (h + [round(err, 6)])[-50:]
            self.s["state"] = "growing"
        err, voted = self.oob(data)
        return {**out, "state": self.s["state"], "trees": len(self.s["trees"]), "error": round(err, 6),
                "voted": voted}


# ---- the vote in the key search


def decide(scores: dict, default: str, margin: float) -> str:
    """The key chosen from each candidate's score (a teacher's label, else the ensemble's margin): modelling2's
    ``default`` unless it scores at or under ``-margin`` and another at or over ``margin`` (the highest; on a tie the
    first in order)."""
    if default not in scores or scores[default] > -margin:
        return default
    best = None
    for p, v in scores.items():
        if p != default and v >= margin and (best is None or v > scores[best]):
            best = p
    return best or default


class Voter:
    """``infer.KEY_VOTE`` for one key search: each class's passing candidates recorded as examples, the unsure ones
    labelled by the teacher while the budget lasts, and the key chosen by ``decide``."""

    def __init__(self, score, examples: dict, decisions: dict, margin: float = 0.3, budget: int = 6, seen: int = 0):
        self.score, self.examples, self.decisions = score, examples, decisions
        self.margin, self.budget, self.seen = margin, budget, seen
        self.taught = self.swapped = 0

    def scores_of(self, eids: dict) -> dict:
        out = {}
        for p, k in eids.items():
            x = self.examples.get(k)
            if x is None:
                continue
            out[p] = float(x["y"]) if x.get("y") in (1, -1) else self.score(x["x"])
        return out

    def __call__(self, rows, times, idx, pool, s):
        from .projinfer import infer as inf
        if not idx:
            return s
        cname = inf.cls_of_row[idx[0]] if inf.cls_of_row else None
        if cname is None:
            return s
        fam = inf.LABELS.get(cname, (cname,))[0]
        opts = [c for c in pool if not c["once"] and not c.get("forced") and c["card"] >= 2]
        eids = {}
        for c in opts:
            k = hid(cname, c["path"])
            x = self.examples.get(k) or {"cls": cname, "fam": fam, "path": c["path"], "y": None}
            x["x"] = [round(v, 6) for v in features(c, opts)]
            x["seen"] = self.seen
            self.examples[k] = x
            eids[c["path"]] = k
        if s not in opts or len(opts) < 2:
            return s
        unsure = sorted((abs(self.score(self.examples[k]["x"])), p) for p, k in eids.items()
                        if self.examples[k].get("y") is None)
        for m, p in unsure:
            if m >= self.margin or self.budget <= 0:
                break
            y, bits = teacher(rows, times, idx, p)
            self.examples[eids[p]].update({"y": y, "bits": bits, "asked": round(self.score(self.examples[eids[p]]["x"]), 4)})
            self.budget -= 1
            self.taught += 1
        guard = int(s.get("multi") or 0) >= 0.5 * s["card"]       # (its objects mostly one event: kept, as by_evidence)
        chosen = decide(self.scores_of(eids), s["path"], self.margin) if guard else s["path"]
        self.decisions[cname] = {"fam": fam, "default": s["path"], "chosen": chosen, "cands": eids, "guard": guard}
        if chosen != s["path"]:
            self.swapped += 1
            return next(c for c in opts if c["path"] == chosen)
        return s


def flips(score, examples: dict, decisions: dict, margin: float) -> list[str]:
    """The families whose key the ensemble would now choose otherwise than at their last search."""
    v = Voter(score, examples, decisions, margin)
    out = set()
    for d in decisions.values():
        if not d.get("guard"):
            continue
        if decide(v.scores_of(d["cands"]), d["default"], margin) != d["chosen"]:
            out.add(d["fam"])
    return sorted(out)


def unsure(score, examples: dict, margin: float) -> list[str]:
    """The examples not yet labelled whose ensemble margin is under ``margin``: the teacher's work, surest last."""
    got = [(abs(score(x["x"])), k) for k, x in examples.items() if x.get("y") is None]
    return [k for m, k in sorted(got) if m < margin]
