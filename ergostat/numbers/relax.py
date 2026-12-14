"""A continuous relaxation of materialization inference's structure, improved by a gradient (the modelling_gradient,
modelling_spsa and modelling_kiefer_wolfowitz templates: one family, three ways of getting the gradient, as the Iris
models ``iris_gradient``, ``iris_spsa`` and ``iris_kiefer_wolfowitz`` get theirs).

**What is relaxed.** modelling2's inference (``projinfer/infer.py``) makes discrete choices and compares numbers with
thresholds. Here each is a real number ``theta``:

- *thresholds*, through a sigmoid into their range: ``fitness`` (the share of its families' events a materialization must
  take), ``key-fdr`` and ``join-fdr`` (the Benjamini-Hochberg alpha of the key and join tests, on a log scale),
  ``key-gain`` (the effect-size floor a key needs beyond chance), ``join-overlap`` (the share of one side's values the
  other must hold for a join);
- *switches*, a sigmoid each, on when ``theta > 0``: ``state-by-score`` (a materialization's state field chosen by the
  Bayesian score rather than by the fold's formula) and ``template-split`` (an id mined from a message template is a
  class's key only when none of its own fields is);
- *a key choice per class* (the field domain that keys the family's objects), a softmax over the search's own choice
  and the other fields that passed its tests, the largest weight chosen;
- *a join per pair of classes* whose inclusion dependency was tested, a sigmoid, kept when ``theta > 0``.

The *rounded* structure (``config``) is what is run and, in the end, written: modelling2's own search with these
thresholds and choices, then its candidates, validator, writer and judge, unchanged.

**The loss** (``loss``): the bounded sample's description length in bits an event under the rounded structure, minus
projinfer's shared score of a structure (``score.judge``, the one every strategy climbs): each kept materialization's prior
(``score.prior``), every event's prequential code in one code (fitted on the first part of the events' time, scored on
the later windows), every event no materialization takes at its raw code, each event breaking an invariant (a key of few
values, a constant, records, objects born twice, two of modelling2's lifecycles merged or one cut, kinds whose objects
never meet, a constraint of the fit broken) or of a kind predicting nothing of its new objects charged as unexplained
and more, against modelling2's own structure at the defaults; plus ``VIOLATION_BITS`` for each of
``infer.validate``'s violations (two starts, events after a finished state, a transition seen once, an attribute
changing).
Materializations short of the fitness threshold, of readings, or of one object are left out, their events unexplained. It
is normalised by the same loss at modelling2's defaults (the anchor): 1.0 is modelling2, under 1.0 better.

**The methods** differ only in how the gradient of the loss is had (``plan`` and ``update``):

- ``gradient``: the delta rule. The relaxation is a distribution over structures (each switch and join on with
  probability ``sigmoid(theta)``, each key choice by its softmax, each threshold a normal around its ``theta``); the
  gradient of the expected loss is the expectation of ``(loss - baseline) * d log p / d theta``, which for a sigmoid or
  a softmax is ``(y - p)``, the draw minus its probability (the delta rule of iris_gradient, ``(p - y) z``), and for a
  normal ``epsilon / sigma``. An epoch draws ``draws`` structures (the folds), grades each on the sample, and steps
  once all are graded (the barrier), with momentum; the baseline is the rounded structure's own loss.
- ``spsa``: simultaneous perturbation. Every coordinate moved at once by ``+-c_k`` (a random sign each), two loss
  evaluations a step whatever the dimension; ``g_i = (L+ - L-) / (2 c_k delta_i)``.
- ``kiefer_wolfowitz``: a central finite difference per coordinate, two evaluations a coordinate a step.

The gains are schedules of the step since the data last changed: ``a_k = a / (k + 1 + A)^alpha``, ``c_k = c / (k +
1)^gamma`` (Spall's alpha 0.602, gamma 0.101); the gradient's learning rate ``lr / (k + 1)^alpha``. ``a`` (and ``lr``)
is the first step's largest move, in units of ``theta``: the first gradient sets the scale (Spall's calibration). A new
sample (the data changed) restarts the schedule (``start``), ``theta`` carried over coordinate by coordinate.

Every loss evaluated is a structure that could be written: the best seen is kept (``best``), and the written structure
is its rounding, once it is under modelling2's loss by ``margin`` (a share of it); until then modelling2's own. The step stops (``done``) after ``patience`` steps without the best improving by ``tol`` of the anchor,
or after ``steps`` steps, until the data changes. Deterministic given the seed. Standard library only."""

from __future__ import annotations

import json
import math
import random
import time
from collections import Counter
from contextlib import contextmanager

METHODS = ("gradient", "spsa", "kiefer_wolfowitz")

# name, (module, attribute) set while a structure is run (None: read by the loss and the validator), low, high, log
THRESHOLDS = [
    ("fitness", None, 0.5, 1.0, False),
    ("key-fdr", ("keys", "FDR"), 1e-4, 0.2, True),
    ("key-gain", ("keys", "GAIN"), 0.1, 0.95, False),
    ("join-fdr", ("joins", "Q"), 1e-4, 0.2, True),
    ("join-overlap", ("joins", "FLOOR"), 0.2, 0.95, False),
]
SWITCHES = [("state-by-score", ("infer", "SCORE_STATE")), ("template-split", ("infer", "DERIVED_SECOND"))]
SURE = 0.5                 # |theta| a discrete choice starts at (a perturbation of c = 1 flips it)
KEYS_MOST = 4              # classes whose key choice is a coordinate, at most (the largest with alternatives)
OPTIONS_MOST = 3           # options a key choice has, at most (the search's own and the commonest others that passed)
JOINS_MOST = 4             # joins that are coordinates, at most (those nearest the overlap threshold)
VIOLATION_BITS = 4.0       # bits an object breaking an invariant costs (infer.validate)
SAMPLE = 3000              # events of the bounded sample the loss is measured on, at most
HISTORY = 400              # points of the anytime curve kept

DEFAULTS = {               # (steps and patience in the method's own steps: about the same evaluations each)
    "gradient": {"lr": 0.5, "momentum": 0.5, "draws": 4, "spread": 0.5, "alpha": 0.602, "steps": 60, "patience": 12},
    "spsa": {"a": 0.5, "c": 1.0, "A": 2.0, "alpha": 0.602, "gamma": 0.101, "steps": 200, "patience": 30},
    "kiefer_wolfowitz": {"a": 0.5, "c": 1.0, "A": 0.0, "alpha": 0.602, "gamma": 0.101, "steps": 20, "patience": 3},
}
COMMON = {"seed": 0, "tol": 0.001, "sample": SAMPLE, "margin": 0.01}


def settings(method: str, given: dict | None = None) -> dict:
    out = {**COMMON, **DEFAULTS[method]}
    for k, v in (given or {}).items():
        if v is not None and k in out:
            out[k] = type(out[k])(v) if not isinstance(out[k], float) else float(v)
    return out


def sig(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, x))))


def logit(p: float) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p / (1 - p))


def _modules():
    from .projinfer import infer, joins, keys
    return {"infer": infer, "joins": joins, "keys": keys}


def defaults() -> dict:
    """modelling2's thresholds and switches as they are now (the anchor)."""
    m = _modules()
    th = {"fitness": 0.95}
    for name, at, *_ in THRESHOLDS:
        if at:
            th[name] = getattr(m[at[0]], at[1])
    return {"thresholds": th, "switches": {n: bool(getattr(m[a[0]], a[1])) for n, a in SWITCHES}, "force": {},
            "override": []}


def _to_theta(name: str, v: float) -> float:
    _, _, lo, hi, lg = next(t for t in THRESHOLDS if t[0] == name)
    if lg:
        lo, hi, v = math.log10(lo), math.log10(hi), math.log10(max(v, 1e-12))
    return logit((v - lo) / (hi - lo))


def _from_theta(name: str, x: float) -> float:
    _, _, lo, hi, lg = next(t for t in THRESHOLDS if t[0] == name)
    if lg:
        v = 10 ** (math.log10(lo) + (math.log10(hi) - math.log10(lo)) * sig(x))
    else:
        v = lo + (hi - lo) * sig(x)
    return float(f"{v:.3g}")            # (three figures: a nudge that moves no threshold is the same structure)


# ---- the sample


class Sample:
    """The bounded sample a loss is measured on: the store's sampled events (whole objects, by their handles' hash),
    flattened as the key search reads them, with the store's value index, profiles and span."""

    def __init__(self, events: list[dict], vc=None, profiles=None, window=None, msgs=None):
        from .projinfer import flat
        from .projinfer import templates as tp
        evs = [e for e in events if not str(e.get("type") or "").startswith("ergostat.")]
        self.msgs = msgs if msgs is not None else {}
        tp.ACTIVE.clear()
        tp.ACTIVE.update(self.msgs)
        self.rows = [tp.derive(flat.flatten(e), self.msgs) for e in evs]
        self.times = [float(e.get("time") or 0.0) for e in evs]
        self.fams = [f"{e.get('source') or ''}/{e.get('type') or ''}" for e in evs]
        self.fam_n = Counter(self.fams)
        self.vals = [{p: str(x) for p, x in r.items() if not isinstance(x, tuple)} for r in self.rows]
        self.nfields = len({p for v in self.vals[:: max(1, len(self.vals) // 500)] for p in v})
        self.vc, self.profiles = vc, profiles
        self.window = tuple(window) if window else None
        self.n = len(self.rows)

    @staticmethod
    def bounded(events: list[dict], most: int = SAMPLE) -> list[dict]:
        """At most ``most`` events, whole objects kept: by the hash of each event's object (its item, else its commonest
        id-like value), the smallest hashes first; events of no object a small share, spread over time."""
        from .projinfer.score import _h
        if len(events) <= most:
            return list(events)
        owned, loose = [], []
        for e in events:
            k = e.get("item")
            if not k:
                d = e.get("data") or {}
                ids = sorted(str(v) for v in d.values() if isinstance(v, (str, int)) and not isinstance(v, bool)
                             and len(str(v)) >= 3)
                k = min(ids, key=_h) if ids else None
            (owned if k else loose).append((_h(k) if k else 0, e))
        loose_n = min(len(loose), most // 5)
        owned.sort(key=lambda x: (x[0], x[1].get("seq") or 0))
        keep = [e for _, e in owned[: most - loose_n]]
        keep += [loose[k * len(loose) // max(1, loose_n)][1] for k in range(loose_n)]
        keep.sort(key=lambda e: (e.get("seq") or 0, e.get("time") or 0.0))
        return keep


# ---- the space of coordinates


def space(sample: Sample) -> list[dict]:
    """The coordinates: thresholds, switches, then key choices and joins found by one search at the defaults."""
    from .projinfer import infer as inf
    coords = [{"id": f"t:{n}", "kind": "threshold", "name": n} for n, *_ in THRESHOLDS]
    coords += [{"id": f"s:{n}", "kind": "switch", "name": n} for n, _ in SWITCHES]
    with applied(defaults()):
        res = inf.infer(sample.times, sample.rows, sample.vc, sample.profiles, sample.window)
    keyed = []
    for c, s in res["subjects"].items():
        own = s["key"][0] if len(s["key"]) == 1 else None
        alts = sorted({x["path"] for x in s.get("tried") or [] if x.get("passed") and "+" not in x["path"]
                       and x["path"] != own and not x.get("once")})
        if alts:
            keyed.append((res["classes"].get(c, 0), c, alts[: OPTIONS_MOST - 1]))
    for _, c, alts in sorted(keyed, key=lambda x: (-x[0], x[1]))[:KEYS_MOST]:
        for k, opt in enumerate([None] + alts):
            coords.append({"id": f"k:{c}:{opt or ''}", "kind": "key", "group": c, "option": opt, "first": k == 0})
    joins = sorted(res.get("joins") or [], key=lambda j: (abs(j["contained"] - 0.5), j["a"], j["b"]))
    for j in joins[:JOINS_MOST]:
        coords.append({"id": f"j:{j['a']}|{j['b']}", "kind": "join", "a": j["a"], "b": j["b"], "kept": j["kept"]})
    return coords


def initial(coords: list[dict], old: dict | None = None) -> list[float]:
    """theta at modelling2's defaults, or carried over from ``old`` (``{id: theta}``) coordinate by coordinate."""
    d = defaults()
    out = []
    for c in coords:
        if old and c["id"] in old:
            out.append(float(old[c["id"]]))
        elif c["kind"] == "threshold":
            out.append(_to_theta(c["name"], d["thresholds"][c["name"]]))
        elif c["kind"] == "switch":
            out.append(SURE if d["switches"][c["name"]] else -SURE)
        elif c["kind"] == "key":
            out.append(SURE if c["first"] else 0.0)
        else:
            out.append(SURE if c["kept"] else -SURE)
    return out


def _groups(coords: list[dict]) -> dict:
    g: dict = {}
    for i, c in enumerate(coords):
        if c["kind"] == "key":
            g.setdefault(c["group"], []).append(i)
    return g


def config(theta: list[float], coords: list[dict]) -> dict:
    """The rounded structure of ``theta``: thresholds at their values, switches and joins on when positive, each key
    choice its largest weight (the first, the search's own, on a tie)."""
    out = defaults()
    for i, c in enumerate(coords):
        if c["kind"] == "threshold":
            out["thresholds"][c["name"]] = _from_theta(c["name"], theta[i])
        elif c["kind"] == "switch":
            out["switches"][c["name"]] = theta[i] > 0
        elif c["kind"] == "join":
            if (theta[i] > 0) != c["kept"]:
                out["override"].append([c["a"], c["b"], theta[i] > 0])
    for g, ix in _groups(coords).items():
        best = max(ix, key=lambda i: (theta[i], -ix.index(i)))
        if coords[best]["option"]:
            out["force"][g] = coords[best]["option"]
    return out


def draw(theta: list[float], coords: list[dict], rng: random.Random, spread: float) -> tuple[dict, list[float]]:
    """One structure drawn from the relaxation at ``theta``, and ``d log p(draw) / d theta`` (the delta rule's ``y - p``
    for a sigmoid or a softmax, ``epsilon / spread`` for a threshold's normal)."""
    grad = [0.0] * len(theta)
    t2 = list(theta)
    for i, c in enumerate(coords):
        if c["kind"] == "threshold":
            e = rng.gauss(0.0, 1.0)
            t2[i] = theta[i] + spread * e
            grad[i] = e / spread
        elif c["kind"] in ("switch", "join"):
            p = sig(theta[i])
            y = 1.0 if rng.random() < p else 0.0
            t2[i] = 1.0 if y else -1.0
            grad[i] = y - p
    for g, ix in _groups(coords).items():
        m = max(theta[i] for i in ix)
        w = [math.exp(theta[i] - m) for i in ix]
        z = sum(w)
        r, acc, pick = rng.random() * z, 0.0, ix[-1]
        for i, wi in zip(ix, w):
            acc += wi
            if r <= acc:
                pick = i
                break
        for i, wi in zip(ix, w):
            grad[i] = (1.0 if i == pick else 0.0) - wi / z
            t2[i] = 1.0 if i == pick else -1.0
    return config(t2, coords), grad


def key_of(cfg: dict) -> str:
    return json.dumps(cfg, sort_keys=True)


@contextmanager
def applied(cfg: dict):
    """The inference run under ``cfg``: its thresholds, switches, forced keys and joins set, restored after."""
    m = _modules()
    saved = []
    force, over = dict(m["infer"].FORCE), dict(m["joins"].OVERRIDE)
    try:                                                # (set inside: a failure part way through is put back too)
        for name, at, *_ in THRESHOLDS:
            if at:
                saved.append((m[at[0]], at[1], getattr(m[at[0]], at[1])))
                setattr(m[at[0]], at[1], cfg["thresholds"].get(name, getattr(m[at[0]], at[1])))
        for name, at in SWITCHES:
            saved.append((m[at[0]], at[1], getattr(m[at[0]], at[1])))
            setattr(m[at[0]], at[1], bool(cfg["switches"].get(name, getattr(m[at[0]], at[1]))))
        m["infer"].FORCE.clear()
        m["infer"].FORCE.update(cfg.get("force") or {})
        m["joins"].OVERRIDE.clear()
        m["joins"].OVERRIDE.update({(a, b): bool(k) for a, b, k in cfg.get("override") or []})
        yield
    finally:
        for mod, attr, v in reversed(saved):
            setattr(mod, attr, v)
        m["infer"].FORCE.clear()
        m["infer"].FORCE.update(force)
        m["joins"].OVERRIDE.clear()
        m["joins"].OVERRIDE.update(over)


# ---- the loss


def _structure(sample: Sample, cfg: dict) -> dict:
    """The rounded structure ``cfg`` run on the sample: its events as ``score.judge`` reads them (each kept materialization's
    events about its objects, every other event raw), its prior, and its counts."""
    from .projinfer import infer as inf
    from .projinfer import score as sc
    with applied(cfg):
        res = inf.infer(sample.times, sample.rows, sample.vc, sample.profiles, sample.window)
    cls_of = list(inf.cls_of_row)
    fitness = cfg["thresholds"].get("fitness", 0.95)
    taken: set = set()
    ents = []
    prior, kept, dropped, viol = 0.0, 0, 0, 0
    nclasses = max(1, len(res["classes"]))
    for n, pj in enumerate(res["materializations"]):
        life = [c for c, v in pj["classes"].items() if not v["reading"]]
        if not life or pj["items"] < 2:
            continue
        key_of_row: dict = {}
        for k, ix in pj["_item_rows"].items():
            for i in ix:
                key_of_row.setdefault(i, str(k))
        rows = sorted(key_of_row)
        fam_n = sum(sample.fam_n[f] for f in {sample.fams[i] for i in rows})
        if len(rows) / max(1, fam_n) < fitness:
            dropped += 1
            continue
        keys = tuple(sorted({p for c in pj["classes"].values() for p in (c.get("key") or [])}))
        ents += [sc.entry(i, sample.times[i], cls_of[i], n, key_of_row[i], None, sample.vals[i], keys) for i in rows]
        viol += sum((pj.get("validation") or {}).get("violations", {}).values())
        named = len(keys) + len(pj.get("attributes") or []) + (1 if pj.get("state_field") else 0)
        prior += sc.prior(1, len(pj["classes"]), named, 0, nclasses, sample.nfields)
        kept += 1
        taken.update(rows)
    ents += [sc.entry(i, sample.times[i], cls_of[i], vals=sample.vals[i]) for i in range(sample.n) if i not in taken]
    return {"entries": ents, "prior": prior, "materializations": kept, "dropped": dropped, "violations": viol,
            "explained": len(taken)}


def loss(sample: Sample, cfg: dict) -> dict:
    """The sample's description length in bits an event under the rounded structure ``cfg`` (module docstring):
    projinfer's shared score of a structure (``score.judge``) against modelling2's own structure at the defaults (the
    reference: its steps that come once an object, its lifecycles), plus ``VIOLATION_BITS`` an object
    ``infer.validate`` finds breaking an invariant."""
    from .projinfer import score as sc
    t0 = time.perf_counter()
    got = _structure(sample, cfg)
    ref = getattr(sample, "ref", None)
    if ref is None:
        base = got if key_of(cfg) == key_of(defaults()) else _structure(sample, defaults())
        ref = sample.ref = sc.reference(base["entries"])
    j = sc.judge(got["entries"], got["prior"], ref)
    total = (j["bits"] - got["prior"]) / max(1, j["scored"]) * sample.n + got["prior"] \
        + VIOLATION_BITS * got["violations"]
    return {"bits": round(total / max(1, sample.n), 5), "materializations": got["materializations"], "dropped": got["dropped"],
            "violations": got["violations"], "constraints": sum((j.get("constraints") or {}).values()),
            "blunt": j["blunt"], "explained": round(got["explained"] / max(1, sample.n), 4),
            "seconds": round(time.perf_counter() - t0, 3)}


# ---- the optimiser: a state plain enough to keep as JSON, the same for a template's blocks and the benchmark


def start(method: str, sample: Sample, opts: dict, old: dict | None = None, data=None) -> dict:
    """A new schedule (the data changed, or the first): the space found on the sample, theta carried from ``old``,
    the anchor (modelling2's defaults) evaluated."""
    coords = space(sample)
    carried = dict(zip((c["id"] for c in old["coords"]), old["theta"])) if old else None
    theta = initial(coords, carried)
    base = defaults()
    anchor = loss(sample, base)
    st = {"method": method, "coords": coords, "theta": theta, "k": 0, "epoch": (old or {}).get("epoch", 0),
          "restarts": (old or {}).get("restarts", -1) + 1, "data": data, "anchor": anchor["bits"],
          "evals": (old or {}).get("evals", 0) + 1, "cache": {key_of(base): anchor["bits"]},
          "best": {"loss": anchor["bits"], "cfg": base, "detail": anchor, "evals": 0},
          "pending": [], "vel": [0.0] * len(theta), "scale": None, "quiet": 0, "done": False,
          "history": [], "started": time.time(), "dim": len(theta)}
    if old and old.get("best") and old["best"]["cfg"] != base:      # the structure written before, measured again
        st["pending"] = []
        lb = loss(sample, old["best"]["cfg"])
        st["evals"] += 1
        st["cache"][key_of(old["best"]["cfg"])] = lb["bits"]
        if lb["bits"] < st["best"]["loss"]:
            st["best"] = {"loss": lb["bits"], "cfg": old["best"]["cfg"], "detail": lb, "evals": 0}
    plan(st, opts)
    return st


def gains(st: dict, opts: dict) -> dict:
    k = st["k"]
    if st["method"] == "gradient":
        return {"lr": opts["lr"] / (k + 1) ** opts["alpha"]}
    return {"a": opts["a"] / (k + 1 + opts["A"]) ** opts["alpha"] * (1 + opts["A"]) ** opts["alpha"],
            "c": opts["c"] / (k + 1) ** opts["gamma"]}


def plan(st: dict, opts: dict) -> None:
    """The evaluations of the next step: two (SPSA), two a coordinate (Kiefer-Wolfowitz), or the epoch's draws and
    the rounded structure (the gradient)."""
    if st["pending"] or st["done"]:
        return
    th, coords = st["theta"], st["coords"]
    rng = random.Random(f"{opts['seed']}:{st['restarts']}:{st['epoch']}")
    pend = []
    if st["method"] == "spsa":
        c = gains(st, opts)["c"]
        delta = [rng.choice((-1.0, 1.0)) for _ in th]
        for sgn in (1.0, -1.0):
            pend.append({"cfg": config([x + sgn * c * d for x, d in zip(th, delta)], coords), "sign": sgn})
        st["delta"], st["c_k"] = delta, c
    elif st["method"] == "kiefer_wolfowitz":
        c = gains(st, opts)["c"]
        for i in range(len(th)):
            for sgn in (1.0, -1.0):
                t2 = list(th)
                t2[i] += sgn * c
                pend.append({"cfg": config(t2, coords), "sign": sgn, "coord": i})
        st["c_k"] = c
    else:
        pend.append({"cfg": config(th, coords), "mode": True})
        for _ in range(int(opts["draws"])):
            cfg, g = draw(th, coords, rng, opts["spread"])
            pend.append({"cfg": cfg, "grad": g})
    for x in pend:
        x["loss"] = st["cache"].get(key_of(x["cfg"]))          # (a structure measured already costs nothing)
    st["pending"] = pend


def due(st: dict) -> int:
    return sum(1 for x in st["pending"] if x["loss"] is None)


def record(st: dict, i: int, got: dict) -> None:
    x = st["pending"][i]
    x["loss"] = got["bits"]
    st["evals"] += 1
    st["cache"][key_of(x["cfg"])] = got["bits"]
    if len(st["cache"]) > 2000:
        for k in list(st["cache"])[:500]:
            del st["cache"][k]
    if got["bits"] < st["best"]["loss"] - 1e-9:
        st["best"] = {"loss": got["bits"], "cfg": x["cfg"], "detail": got, "evals": st["evals"]}


def evaluate(st: dict, sample: Sample, budget_s: float = 1e9, most: int | None = None) -> int:
    """The pending evaluations, as many as ``budget_s`` seconds allow (one at least)."""
    t0, n = time.perf_counter(), 0
    for i, x in enumerate(st["pending"]):
        if x["loss"] is not None:
            continue
        if n and (time.perf_counter() - t0 >= budget_s or (most is not None and n >= most)):
            break
        record(st, i, loss(sample, x["cfg"]))
        n += 1
    return n


def update(st: dict, opts: dict) -> dict | None:
    """The step, once every evaluation of it is in: the gradient estimated, theta moved, the next step planned."""
    if not st["pending"] or due(st):
        return None
    pend, th = st["pending"], st["theta"]
    a0 = st["anchor"] or 1.0
    g = [0.0] * len(th)
    if st["method"] == "spsa":
        lp = next(x["loss"] for x in pend if x["sign"] > 0) / a0
        lm = next(x["loss"] for x in pend if x["sign"] < 0) / a0
        g = [(lp - lm) / (2 * st["c_k"] * d) for d in st["delta"]]
    elif st["method"] == "kiefer_wolfowitz":
        for i in range(len(th)):
            lp = next(x["loss"] for x in pend if x["coord"] == i and x["sign"] > 0) / a0
            lm = next(x["loss"] for x in pend if x["coord"] == i and x["sign"] < 0) / a0
            g[i] = (lp - lm) / (2 * st["c_k"])
    else:
        base = next(x["loss"] for x in pend if x.get("mode")) / a0
        draws = [x for x in pend if not x.get("mode")]
        for x in draws:
            for i, gi in enumerate(x["grad"]):
                g[i] += (x["loss"] / a0 - base) * gi / len(draws)
    big = max((abs(x) for x in g), default=0.0)
    if st["scale"] is None and big > 0:
        st["scale"] = 1.0 / big                    # (the first gradient sets the scale: a's first move is a)
    s = st["scale"] or 0.0
    gn = gains(st, opts)
    if st["method"] == "gradient":
        st["vel"] = [opts["momentum"] * v + x for v, x in zip(st["vel"], g)]
        step = [gn["lr"] * s * v for v in st["vel"]]
    else:
        step = [gn["a"] * s * x for x in g]
    st["theta"] = [max(-8.0, min(8.0, t - d)) for t, d in zip(th, step)]
    before = st.get("last_best", st["anchor"])
    better = before - st["best"]["loss"] > opts["tol"] * a0
    st["quiet"] = 0 if better else st["quiet"] + 1
    st["last_best"] = st["best"]["loss"]
    said = {"k": st["k"], "gradient": max((abs(x) for x in g), default=0.0), "move": max((abs(x) for x in step),
            default=0.0), "best": st["best"]["loss"], "evals": st["evals"], **gn}
    st["k"] += 1
    st["epoch"] += 1
    st["pending"] = []
    st["history"] = (st["history"] + [[round(time.time() - st["started"], 2), st["evals"], st["best"]["loss"]]])[-HISTORY:]
    if st["quiet"] >= opts["patience"] or st["k"] >= opts["steps"]:
        st["done"] = True
    plan(st, opts)
    return said


def written(st: dict, opts: dict) -> dict:
    """The structure to write: the best seen, when it beats the anchor by ``margin`` of it (a share: the evidence to
    leave modelling2's own structure must be clear, the loss of a sample being an estimate); else modelling2's."""
    if st and st.get("best") and st["anchor"] - st["best"]["loss"] > opts["margin"] * (st["anchor"] or 1.0):
        return st["best"]["cfg"]
    return defaults()


def gain_now(st: dict, opts: dict) -> float:
    """The loop gain now: a_k (SPSA, Kiefer-Wolfowitz) or the learning rate (the gradient)."""
    g = gains(st, opts)
    return round(g.get("a", g.get("lr", 0.0)), 6)


def lean(st: dict) -> dict:
    """The state without what is only needed while a step is evaluated (for a reading or a page)."""
    return {k: v for k, v in st.items() if k not in ("cache",)}
