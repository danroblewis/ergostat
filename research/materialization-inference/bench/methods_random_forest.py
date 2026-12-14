"""The modelling_random_forest template as a bench method: ``run(events, apply_to=None, budget_s=120, seed=0, log=None,
curve=None)`` (methods_ensemble.py; bench.py --method methods_random_forest:run)."""

from __future__ import annotations

import methods_ensemble


def run(events, apply_to=None, budget_s: float = 120.0, seed: int = 0, log=None, curve=None, **kw):
    kw.setdefault("knobs", {"trees": 60, "least": 15, "target": 0.1, "plateau": 0.01, "depth": 3, "most": 2})
    return methods_ensemble.run("random_forest", events, apply_to, budget_s, seed, log, curve, **kw)
