"""Successive halving over the materialization inference's choices (the modelling_halving template; docs/MODELLING_HALVING.md).

The inference (``numbers/projinfer``) makes many choices by fixed thresholds: how strong a key's evidence against
chance must be (a false discovery rate, a gain), when a key is too coarse, when a field naming another kind's objects
is a join, when an id inside a message may key a class, when a periodic class is an object reporting its status. Each
setting of those knobs is a **trial**: a whole way of inferring the record, giving a whole set of materializations. A
bracket draws ``n`` challengers, each the incumbent's setting with a few knobs redrawn (seeded), and runs them as
successive halving does (Li et al., Hyperband): every challenger infers on a small slice of the sample (``slice``
events, whole objects chosen by their handle's hash), the best ``1/eta`` are promoted to a slice ``eta`` times larger,
and so on; most bad settings die cheaply and only survivors are run on many events. The **incumbent** (the setting the
materializations were last inferred with; modelling2's at first) is never stopped by a challenger on a smaller slice: it
meets the last survivor on the last rung's slice, the same events for both, and is replaced only when the challenger
beats it there by ``margin`` bits an event.

The score of a trial is the description length of the slice's events under the materializations it infers (``score.code``:
prequential, fitted on the slice's earlier events and scored on its later ones, plus ``score.prior``): every event an
object of a materialization is coded by which object it is, its kind and its values given the object; every other event
raw. Fewer bits is better. Field names are never read for meaning: only values.

The bracket's size is a stock with a controller: an incumbent that keeps its place has the next bracket open ``eta``
times fewer challengers, down to none (at rest: the incumbent alone, as modelling2 runs); a challenger that wins, a
new kind of event, or a drifting materialization restore it to ``trials``.

Standard library only; deterministic given the seed and the sample."""

from __future__ import annotations

import contextlib
import math
import random
import time

from .projinfer import flat
from .projinfer import infer as inf
from .projinfer import joins as jn
from .projinfer import keys as ks
from .projinfer import score as sc
from .projinfer import templates as tp

ETA = 3                     # 1/eta promoted a rung, each rung's slice eta times larger
TRIALS = 27                 # challengers a bracket opens at most (27, 9, 3, 1: four rungs)
SLICE = 250                 # events of the first rung's slice
MARGIN = 0.02               # bits an event a challenger must beat the incumbent by, on the same slice
CHANGED = (1, 3)            # knobs redrawn in a challenger, at least and at most

# the knobs: (module, attribute) -> the values a trial may take (the module's own value, modelling2's, is the default)
MODULES = {"keys": ks, "infer": inf, "joins": jn}
SPACE = {
    ("keys", "FDR"): [0.001, 0.005, 0.01, 0.02, 0.05],
    ("keys", "GAIN"): [0.25, 0.35, 0.5, 0.65, 0.8],
    ("keys", "COARSE"): [0.3, 0.4, 0.5, 0.6, 0.7],
    ("keys", "PER_EVENT"): [1.2, 1.5, 2.0, 3.0],
    ("keys", "MOST"): [2, 3, 4],
    ("infer", "KEY_EVIDENCE"): [None, 1.0, 2.0, 4.0],
    ("infer", "SCORE_STATE"): [False, True],
    ("infer", "DERIVED_SECOND"): [True, False],
    ("infer", "SAME_NAMES"): [True, False],
    ("infer", "STATUS_OBJECT"): [True, False],
    ("infer", "RUN"): [1.5, 2, 3, 4],
    ("joins", "FLOOR"): [0.3, 0.4, 0.5, 0.6, 0.7],
    ("joins", "GAIN"): [0.25, 0.35, 0.5, 0.65, 0.8],
}


def name(k) -> str:
    return f"{k[0]}.{k[1]}"


def defaults() -> dict:
    """The knobs as the modules have them (modelling2's own setting)."""
    return {name(k): getattr(MODULES[k[0]], k[1]) for k in SPACE}


def norm(cfg: dict | None) -> dict:
    """A setting with every knob (those it leaves out at the default)."""
    return {**defaults(), **{k: v for k, v in (cfg or {}).items() if k in defaults()}}


@contextlib.contextmanager
def applied(cfg: dict | None):
    """The modules' knobs set to ``cfg`` for the block, put back after."""
    before = defaults()
    try:
        for k in SPACE:
            n = name(k)
            if cfg and n in cfg:
                setattr(MODULES[k[0]], k[1], cfg[n])
        yield
    finally:
        for k in SPACE:
            setattr(MODULES[k[0]], k[1], before[name(k)])


def challengers(incumbent: dict, n: int, rng: random.Random) -> list[dict]:
    """``n`` settings, each the incumbent's with one to three knobs redrawn; none twice, none the incumbent."""
    inc = norm(incumbent)
    seen = {_sig(inc)}
    out = []
    keys = sorted(SPACE, key=name)
    for _ in range(n * 20):
        if len(out) >= n:
            break
        c = dict(inc)
        for k in rng.sample(keys, rng.randint(*CHANGED)):
            c[name(k)] = rng.choice([v for v in SPACE[k] if v != inc[name(k)]] or SPACE[k])
        s = _sig(c)
        if s not in seen:
            seen.add(s)
            out.append(c)
    return out


def _sig(c: dict) -> str:
    return repr(sorted(c.items()))


def diff(cfg: dict) -> dict:
    """The knobs a setting holds away from modelling2's."""
    d = defaults()
    return {k: v for k, v in norm(cfg).items() if v != d.get(k)}


# ---- slices: whole objects, by their handle's hash


def order(rows: list[tuple], seed: int) -> list[dict]:
    """The sample's events ``(ev, h, r)`` in slice order: by their handle's hash (a series' hash when they have no
    handle) salted by the seed, so every event of one object (or series) is in a slice or out of it together, and a
    smaller slice is the start of a larger one (the rungs' slices are nested)."""
    salt = random.Random(seed).getrandbits(63)
    keyed = []
    for i, (e, h, r) in enumerate(rows):
        k = h if h is not None else r
        keyed.append(((int(k) ^ salt) if k is not None else (i * 2654435761) % (2 ** 63), i, e))
    keyed.sort(key=lambda x: (x[0], x[1]))
    return [e for _, _, e in keyed]


def sliced(ordered: list[dict], n: int) -> list[dict]:
    """The first ``n`` events of the slice order (a whole object past ``n`` kept whole), in time order."""
    got = ordered[:n]
    got.sort(key=lambda e: (float(e.get("time") or 0.0), int(e.get("seq") or 0)))
    return got


def schedule(n: int, eta: int, first: int, full: int) -> list[tuple[int, int]]:
    """The bracket's rungs: (challengers, slice) from ``n`` challengers on ``first`` events, ``1/eta`` kept and the
    slice ``eta`` times larger each rung, to one challenger; the last slice the whole sample's ``full`` at most."""
    out, k, s = [], max(0, n), max(1, first)
    while k > 0:
        out.append((k, min(s, full)))
        if k == 1 or s >= full:
            break
        k, s = max(1, math.ceil(k / eta)), s * eta
    return out


# ---- a trial: the inference on a slice, scored


def prepare(evs: list[dict], msgs) -> tuple[list[float], list[dict], list[dict]]:
    """The events as the key search reads them (modelling2.search's own preparation)."""
    from ..library.run import modelling2 as m2
    evs = [e for e in evs if not str(e.get("type") or "").startswith("ergostat.")]
    evs = m2.inherit(evs)
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    rows = [tp.derive(flat.flatten(e), msgs) for e in evs]
    times = [float(e.get("time") or 0.0) for e in evs]
    return times, rows, evs


def trial(cfg: dict, evs: list[dict], vc, profs, window, msgs) -> dict:
    """The inference run on ``evs`` under setting ``cfg``, and its score: ``{bits, events, prior, per_event,
    materializations, seconds}`` (bits: the prior and the held-out code together; fewer is better)."""
    t0 = time.perf_counter()
    times, rows, evs = prepare(evs, msgs)
    if not rows:
        return {"bits": 0.0, "events": 0, "prior": 0.0, "per_event": 0.0, "materializations": 0, "seconds": 0.0}
    with applied(cfg):
        try:
            res = inf.infer(times, rows, vc, profs or None, window)
        except Exception as e:                            # noqa: BLE001 - a setting that breaks the inference loses
            return {"bits": math.inf, "events": 0, "prior": 0.0, "per_event": math.inf, "materializations": 0,
                    "seconds": time.perf_counter() - t0, "error": f"{type(e).__name__}: {e}"[:200]}
        got = score_of(res, rows, times, evs)
    got["seconds"] = round(time.perf_counter() - t0, 3)
    return got


def score_of(res: dict, rows: list[dict], times: list[float], evs: list[dict]) -> dict:
    """The description length of the events under the inference's materializations: each event an object of a materialization
    the candidate finder would draft (a lifecycle, two objects or more) coded as that object's; the rest raw. Every
    event's kind is its family (source and type), the same for every setting, so settings are compared alike."""
    obj: dict[int, tuple] = {}
    n_proj = kinds = named = 0
    for pj in res.get("materializations") or []:
        life = {c for c, v in (pj.get("classes") or {}).items() if not v.get("reading")}
        if not life or pj.get("items", 0) < 2:
            continue
        n_proj += 1
        kinds += len(pj["classes"])
        named += len({p for v in pj["classes"].values() for p in (v.get("key") or [])})
        for k, ix in pj["_item_rows"].items():
            for i in ix:
                if inf.cls_of_row[i] in life:
                    obj.setdefault(i, (pj["id"], k))
    stream = []
    fields = set()
    for i, r in enumerate(rows):
        vals = {p: str(x) for p, x in r.items() if not isinstance(x, tuple)}
        fields.update(vals)
        fam = f"{evs[i].get('source')}/{evs[i].get('type')}"
        stream.append((times[i], obj.get(i), fam, None, vals))
    c = sc.code(stream)
    prior = sc.prior(n_proj, kinds, named, 0, len(res.get("classes") or {}), len(fields))
    bits = c["bits"] + prior
    return {"bits": round(bits, 3), "events": c["events"], "prior": round(prior, 2),
            "per_event": round(bits / max(1, c["events"]), 4), "raw": round(c["raw"], 3),
            "materializations": n_proj, "objects": c["objects"]}


# ---- the bracket


def open_bracket(state: dict, n: int, seed: int, number: int) -> dict:
    """A new bracket of ``n`` challengers to the incumbent (seeded by the seed and the bracket's number)."""
    rng = random.Random(f"{seed}/{number}")
    return {"number": number, "configs": challengers(state.get("incumbent") or {}, n, rng), "rung": 0,
            "alive": list(range(n)), "scores": {}, "evaluations": 0, "seconds": 0.0}


def run(br: dict, state: dict, ordered: list[dict], ctx: tuple, eta: int, first: int, margin: float,
        deadline: float | None = None, curve=None, clock=time.perf_counter, hard: bool = False) -> dict | None:
    """The bracket run rung by rung until it is crowned (returned: ``{config, challenger, lead, ...}``) or the deadline
    passes between rungs (None: it goes on next time, from its rung). ``ctx``: (vc, profiles, window, messages).
    ``curve(evaluations, best_per_event, rung)`` is called after each trial. ``hard``: the deadline ends the bracket
    (its best so far meets the incumbent on the rung's slice) rather than pausing it."""
    full = len(ordered)
    n = len(br["configs"])
    plan = schedule(n, eta, first, full)
    inc = norm(state.get("incumbent"))
    t_start = clock()
    while True:
        if br["rung"] >= len(plan) or not br["alive"]:
            break
        k, size = plan[br["rung"]]
        evs = sliced(ordered, size)
        got = {}
        for i in br["alive"]:
            got[i] = trial(br["configs"][i], evs, *ctx)
            br["evaluations"] += 1
            if curve:
                curve(br["evaluations"], min(g["per_event"] for g in got.values()), br["rung"])
        ranked = sorted(br["alive"], key=lambda i: (got[i]["bits"], i))
        br["scores"][str(br["rung"])] = {str(i): got[i]["per_event"] for i in br["alive"]}
        # the last rung; or, with ``hard``, the deadline passed: the best so far meets the incumbent on this slice
        if br["rung"] == len(plan) - 1 or hard and deadline is not None and clock() >= deadline:
            best = ranked[0]
            mine = trial(inc, evs, *ctx)                 # the incumbent on the same slice, the same events
            br["evaluations"] += 1
            if curve:
                curve(br["evaluations"], min(mine["per_event"], got[best]["per_event"]), br["rung"])
            events = max(1, mine["events"])
            lead = (mine["bits"] - got[best]["bits"]) / events     # bits an event the challenger saves
            won = math.isfinite(got[best]["bits"]) and lead > margin and got[best]["events"] == mine["events"]
            br["seconds"] += clock() - t_start
            return {"config": br["configs"][best] if won else inc, "challenger": won, "lead": round(lead, 4),
                    "slice": len(evs), "incumbent": mine, "best": got[best], "evaluations": br["evaluations"],
                    "rungs": len(plan), "number": br["number"], "changed": diff(br["configs"][best])}
        keep = max(1, math.ceil(len(ranked) / eta))
        br["alive"] = ranked[:keep]
        br["rung"] += 1
        if deadline is not None and clock() >= deadline:
            br["seconds"] += clock() - t_start
            return None
    br["seconds"] += clock() - t_start
    return {"config": inc, "challenger": False, "lead": 0.0, "slice": 0, "evaluations": br["evaluations"],
            "rungs": len(plan), "number": br["number"], "changed": {}}


def after(state: dict, crowned: dict, trials: int, eta: int) -> None:
    """The bracket's size after a crown (the controller of the stock ``challengers``): kept, ``eta`` times fewer (to
    none: at rest); replaced, back to ``trials``."""
    if crowned["challenger"]:
        state["incumbent"] = crowned["config"]
        state["challengers"] = trials
        state["streak"] = 0
        state["replaced"] = int(state.get("replaced") or 0) + 1
    else:
        n = int(state.get("challengers", trials))
        state["challengers"] = 0 if n <= eta else max(eta, n // eta)
        state["streak"] = int(state.get("streak") or 0) + 1
    state["lead"] = crowned.get("lead")
    state["brackets"] = int(state.get("brackets") or 0) + 1
    hist = state.setdefault("history", [])
    hist.append({k: crowned.get(k) for k in ("number", "challenger", "lead", "slice", "evaluations", "rungs",
                                             "changed")} | {"at": round(time.time(), 1)})
    del hist[:-20]


def wake(state: dict, trials: int, why: str) -> None:
    """New kinds of event, or a materialization drifting: the bracket's size back to ``trials``."""
    if int(state.get("challengers", trials)) < trials:
        state["challengers"] = trials
        state["woken"] = why


# ---- the validator's variants, halved


def variants(x: dict, evs: list[dict], fitness: float, compiled, validate, eta: int, first: int) -> dict:
    """A candidate's variants (full, kinds, nostate, main) as trials: each held on the newest ``first`` of its events,
    the best ``1/eta`` promoted to ``eta`` times as many, to the whole; returns the variants that
    survive (the validator decides among them on all its events, as modelling2's does). ``compiled(text)``: the
    variant's materialization, or None; ``validate(kind, evs, state_path)``: draft.validate's result with its score."""
    texts = {}
    for v, t in (x.get("variants") or {}).items():
        if t not in texts.values():
            texts[v] = t
    if len(texts) <= 1:
        return texts
    mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
    kinds = {v: compiled(t) for v, t in texts.items()}
    alive = [v for v in texts if kinds[v] is not None]
    if len(alive) <= 1:
        return {v: texts[v] for v in alive} or texts
    mine.sort(key=lambda e: (float(e.get("time") or 0.0), int(e.get("seq") or 0)))
    size = first
    while len(alive) > 1 and size < len(mine):
        part = mine[-size:]                          # the newest of its events (held out: fitted on their earlier half)
        got = {v: validate(kinds[v], part, x.get("state_path") if v == "full" else None) for v in alive}

        def rank(v, got=got):
            g = got[v]
            s = g.get("score") or {}
            ok = g.get("violations") == 0 and (g.get("fitness") or 0) >= fitness
            return (not ok, (s.get("prior", 0.0) + s.get("bits", 0.0)) if s.get("events") else math.inf,
                    list(texts).index(v))
        alive = sorted(alive, key=rank)[:max(1, math.ceil(len(alive) / eta))]
        size *= eta
    return {v: texts[v] for v in alive}

