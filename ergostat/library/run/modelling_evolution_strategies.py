"""The modelling_evolution_strategies template's programs (docs/MODELLING_EVOLUTION_STRATEGIES.md): modelling2's, with
the structure its key search writes chosen by evolution strategies over a continuous relaxation of it
(``numbers/projinfer_relax/es.py``). Its state is modelling2's (one modelling template a model), the method's own kept
in the store's meta (``relax:es``).

    modelling_evolution_strategies keys [settings]
        the key finder: modelling2's inference over the sample, then generations of mirrored pairs over its structure's
        soft weights and (one pair a run) its thresholds; the best rounded structure written when it beats the
        inference's own; then drafted, validated and written as modelling2 does
    modelling_evolution_strategies improve [settings]
        the improver: generations on the sample as it is while the search is not settled; the key search again only
        when the structure to write changed
    modelling_evolution_strategies step-size [settings]
        the step-sizer: the step size grown while too few mirrored pairs are informative, shrunk while nearly all are
    modelling_evolution_strategies sigma|informative|loss|spread|unsettled
        sensors: the step size; the informative share of the last generation's pairs; the written structure's loss in
        bits; the last generation's fitness standard deviation; 1 while the search is not settled, else 0
    modelling_evolution_strategies fold|profile|keys-due|candidates|validate|write|drift|unexplained|coverage|violations
        modelling2's own (library/run/modelling2.py)

Settings: --fitness, --seed, --pairs, --sigma, --alpha, --generations, --patience, --informative, --thresholds,
--budget. Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import sys

from . import modelling2 as m2
from . import relax as rl
from .common import note, project

NAME = "modelling_evolution_strategies"
KEY = "relax:es"
GENERATION = "es-generation"


def settings(argv: list[str]) -> tuple:
    from ...numbers.projinfer_relax import es
    d = es.defaults()
    ap = argparse.ArgumentParser(prog=NAME)
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--seed", type=int, default=d["seed"])
    ap.add_argument("--pairs", type=int, default=d["pairs"])
    ap.add_argument("--sigma", type=float, default=d["sigma"])
    ap.add_argument("--alpha", type=float, default=d["alpha"])
    ap.add_argument("--generations", type=int, default=d["generations"])
    ap.add_argument("--patience", type=int, default=d["patience"])
    ap.add_argument("--informative", type=float, default=d["informative"])
    ap.add_argument("--thresholds", type=int, default=d["thresholds"])
    ap.add_argument("--budget", type=float, default=d["budget"])
    a = ap.parse_args(argv)
    cfg = {**d, "seed": a.seed, "pairs": max(1, min(50, a.pairs)), "sigma": max(0.05, min(6.0, a.sigma)),
           "alpha": max(0.0, min(10.0, a.alpha)), "generations": max(1, min(50, a.generations)),
           "patience": max(1, a.patience), "informative": max(0.0, min(1.0, a.informative)),
           "thresholds": max(0, min(4, a.thresholds)), "budget": max(1.0, min(240.0, a.budget))}
    return a, cfg


def _emit(p):
    put = rl.emitter(p, GENERATION)

    def emit(gen: int, members: list, update: dict) -> None:
        iid = f"{gen:06d}"
        for m in members:
            put(iid, "scored", {"generation": gen, **m})
        put(iid, "updated", {"generation": gen, **update})
    return emit


def keys(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import es
    a, cfg = settings(argv)
    m2.drain()
    p = project()
    got = rl.search(p, es, KEY, cfg, fresh=True, emit=_emit(p))
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    rl.summary(NAME, got)
    m2.onward(p, a.fitness)
    return 0


def improve(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import es
    a, cfg = settings(argv)
    m2.drain()
    p = project()
    got = rl.improve(p, es, KEY, cfg, emit=_emit(p))
    if got is None:
        note("improve: nothing to improve (no search yet, or the search is settled)")
        return 0
    rl.summary(NAME, got)
    if got["rewritten"]:
        m2.onward(p, a.fitness)
    return 0


def step_size(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import es
    _, cfg = settings(argv)
    m2.drain()
    p = project()
    state = rl.load_state(p, KEY)
    state.setdefault("sigma", cfg["sigma"])
    said = es.hold(state, cfg)
    rl.save_state(p, KEY, state)
    note(f"step-size: {said} (informative share {state.get('informative')})")
    return 0


def _sensor(field: str, default, fmt=float):
    def read(argv: list[str]) -> int:
        print(fmt(rl.reading(KEY, field, default)))
        return 0
    return read


def unsettled(argv: list[str]) -> int:
    from .common import project as pj
    st = rl.load_state(pj(), KEY)
    print(0 if not st.get("runs") or st.get("settled") else 1)
    return 0


def main(argv: list[str]) -> int:
    from ...numbers.projinfer_relax import es
    own = {"keys": keys, "improve": improve, "step-size": step_size, "unsettled": unsettled,
           "sigma": _sensor("sigma", es.defaults()["sigma"]), "informative": _sensor("informative", 1.0),
           "loss": _sensor("bits", 0.0), "spread": _sensor("fitness_sd", 0.0)}
    if argv and argv[0] in own:
        return own[argv[0]](argv[1:])
    if argv and argv[0] in ("fold", "profile", "keys-due", "candidates", "validate", "write", "drift", "unexplained",
                            "coverage", "violations"):
        return m2.main(argv)
    print(f"usage: {NAME} {{{','.join(own)},fold,profile,keys-due,candidates,validate,write,drift,unexplained,"
          f"coverage,violations}} ...", file=sys.stderr)
    return 2
