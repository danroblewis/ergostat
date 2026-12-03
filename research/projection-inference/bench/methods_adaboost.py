"""The modelling_adaboost template as a bench method: ``run(events, apply_to=None, budget_s=120, seed=0, log=None,
curve=None)`` (methods_ensemble.py; bench.py --method methods_adaboost:run)."""

from __future__ import annotations

import methods_ensemble


def run(events, apply_to=None, budget_s: float = 120.0, seed: int = 0, log=None, curve=None, **kw):
    kw.setdefault("knobs", {"rounds": 40, "target": 0.05, "rate": 1.0, "most": 5})
    return methods_ensemble.run("adaboost", events, apply_to, budget_s, seed, log, curve, **kw)
