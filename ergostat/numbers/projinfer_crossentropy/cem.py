"""The cross-entropy method (Rubinstein) over a ``space.Space``'s structural choices.

The search is not a structure but a **distribution** over structures: for each choice (a class's key, two classes
one kind of object or not) a probability for each of its options, the choices independent. Each **generation**:

1. ``population`` structures are drawn from it (seeded: the same seed, data and state give the same draws), and the
   best structure so far (the incumbent, re-scored on the data as it is now) is put beside them;
2. each is scored (``Space.bits``: fewer bits is better);
3. the best ``elite`` share of them is kept (the elite);
4. each choice's probabilities are moved toward the elite's frequencies of its options: ``p <- (1 - smoothing) p +
   smoothing f``, then floored (each option at ``floor`` shared among the others, and normalised) so no option
   reaches 0 or 1 too early.

The distribution's **entropy** (each choice's, a share of its most, averaged) is measured after each generation: it
starts near its most (nothing decided) and falls as the elite agree. The search **rests** once it is at most
``rest`` and the best structure has stayed the same ``patience`` generations: nothing is run until the data changes.
New data (or drift) **re-opens** it: each choice mixed back toward uniform by ``reopen``, a choice new since (a new
class, a new pair) starting where ``infer`` put it with weight ``lean``.

The distribution, the incumbent and the measures are plain JSON (the store's meta ``cem``), carried from step to step.
Standard library only."""

from __future__ import annotations

import math
import random
import time

from .space import Space, entropy

DEFAULTS = {"population": 30, "elite": 0.2, "smoothing": 0.7, "floor": 0.02, "generations": 8, "rest": 0.15,
            "patience": 2, "reopen": 0.1, "lean": 0.6, "margin": 0.005, "seed": 0, "budget": 20.0,
            "doubt": 8.0}
HISTORY = 60               # generations kept in the state's history


def _norm(p: dict, floor: float) -> dict:
    """Floored and normalised: ``floor`` shared among the options other than the likeliest, so a choice of any number
    of options can still settle (its entropy fall under ``rest``)."""
    k = len(p)
    floor = floor / (k - 1) if k > 1 else 0.0
    q = {o: max(floor, x) for o, x in p.items()}
    z = sum(q.values())
    return {o: x / z for o, x in q.items()}


def initial(space: Space, old: dict | None, cfg: dict, reopen: bool) -> dict:
    """The distribution for this space: each choice's as it was (re-opened by ``reopen`` when the data changed); a
    new one leaning ``lean`` to infer's own option, the rest shared."""
    old = old or {}
    dist = {}
    for d in space.decisions:
        opts = space.options[d]
        prev = old.get(d)
        if prev and set(prev) == set(opts):
            p = {o: float(prev[o]) for o in opts}
            if reopen:
                p = {o: (1 - cfg["reopen"]) * x + cfg["reopen"] / len(opts) for o, x in p.items()}
        else:
            own = space.default[d]
            rest = (1 - cfg["lean"]) / max(1, len(opts) - 1)
            p = {o: (cfg["lean"] if o == own else rest) for o in opts}
        dist[d] = _norm(p, cfg["floor"])
    return dist


def draw(dist: dict, rng: random.Random) -> dict:
    s = {}
    for d in sorted(dist):
        r, acc = rng.random(), 0.0
        p = dist[d]
        pick = None
        for o in sorted(p):
            acc += p[o]
            if r < acc:
                pick = o
                break
        s[d] = pick if pick is not None else max(sorted(p), key=lambda o: p[o])
    return s


def update(dist: dict, elite: list[dict], smoothing: float, floor: float) -> dict:
    out = {}
    n = max(1, len(elite))
    for d, p in dist.items():
        f = {o: 0.0 for o in p}
        for s in elite:
            if s.get(d) in f:
                f[s[d]] += 1.0 / n
        out[d] = _norm({o: (1 - smoothing) * p[o] + smoothing * f[o] for o in p}, floor)
    return out


def measures(dist: dict) -> dict:
    """The distribution's entropy (averaged over its choices, each a share of its most) and its open choices (the
    likeliest option under 0.9)."""
    if not dist:
        return {"entropy": 0.0, "open": 0}
    return {"entropy": round(sum(entropy(p) for p in dist.values()) / len(dist), 4),
            "open": sum(1 for p in dist.values() if max(p.values()) < 0.9)}


def search(space: Space, state: dict | None, cfg: dict | None = None, reopen: bool = False, budget_s: float | None = None,
           curve=None, force: bool = False) -> dict:
    """Generations of the method on one space, from ``state`` (the last step's, or None); the new state:
    ``{dist, best, best_bits, default_bits, chosen, gen, evals, entropy, open, stable, settled, history}``. ``chosen``
    is the structure to write: the best, when it beats infer's own by ``margin`` of its bits, else infer's own.
    ``curve(seconds, evaluations, best_bits)``: called after each generation (an anytime curve). ``force``: run
    even when settled (a bench's budget)."""
    cfg = {**DEFAULTS, **(cfg or {})}
    state = dict(state or {})
    t0 = time.perf_counter()
    budget = cfg["budget"] if budget_s is None else budget_s
    dist = initial(space, state.get("dist"), cfg, reopen)
    gen = int(state.get("gen") or 0)
    evals0 = space.evaluations
    default = space.fill(None)
    default_bits = space.bits(default)
    best = space.fill(state.get("best"))
    best_bits = space.bits(best)
    if default_bits < best_bits:
        best, best_bits = default, default_bits
    stable = int(state.get("stable") or 0) if not reopen else 0
    hist = list(state.get("history") or [])
    m = measures(dist)
    settled = bool(state.get("settled")) and not reopen and m["entropy"] <= cfg["rest"]
    ran = 0
    n_elite = max(1, int(math.ceil(cfg["elite"] * cfg["population"])))
    while ran < cfg["generations"] and (force or not settled) and time.perf_counter() - t0 < budget:
        rng = random.Random(f"{cfg['seed']}:{gen}")
        pop = [draw(dist, rng) for _ in range(cfg["population"])] + [best]
        scored = sorted(((space.bits(s), n, s) for n, s in enumerate(pop)), key=lambda x: (x[0], x[1]))
        elite = [s for _, _, s in scored[:n_elite]]
        dist = update(dist, elite, cfg["smoothing"], cfg["floor"])
        top_bits, _, top = scored[0]
        if top_bits < best_bits - 1e-9 and top != best:
            best, best_bits, stable = top, top_bits, 0
        else:
            stable += 1
        gen += 1
        ran += 1
        m = measures(dist)
        hist.append({"gen": gen, "best": round(best_bits, 1),
                     "elite": round(sum(b for b, _, _ in scored[:n_elite]) / n_elite, 1),
                     "entropy": m["entropy"], "open": m["open"]})
        if curve is not None:
            curve(time.perf_counter() - t0, space.evaluations, best_bits)
        settled = m["entropy"] <= cfg["rest"] and stable >= cfg["patience"]
    better = best_bits < default_bits - cfg["margin"] * abs(default_bits)
    chosen = best if better else default
    return {"dist": dist, "best": best, "best_bits": round(best_bits, 2), "default_bits": round(default_bits, 2),
            "chosen": chosen, "changed": sorted(d for d in chosen if chosen[d] != default[d]),
            "gen": gen, "ran": ran, "evals": int(state.get("evals") or 0) + space.evaluations - evals0,
            "entropy": m["entropy"], "open": m["open"], "stable": stable, "settled": settled,
            "decisions": len(space.decisions), "history": hist[-HISTORY:],
            "seconds": round(time.perf_counter() - t0, 3)}
