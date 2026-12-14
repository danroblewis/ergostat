"""The modelling_adaptive_gain template as a bench method (docs/MODELLING_ADAPTIVE_GAIN.md): modelling2's pipeline
with the key search's structure chosen by per-parameter controllers (the sign test, Rprop with momentum, the bold
driver's gain) over its continuous relaxation (ergostat/numbers/projinfer_relax/gain.py), under a wall-clock budget.

    run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None, chunk=5000) -> [materialization]

The same driver as methods_evolution_strategies.run_relax (the budget shared by the key searches, the anytime curve
``(seconds, evaluations, best bits)`` told to ``curve``); the bold driver runs inline after each step. Needs ergostat
importable (``uv run``)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def run(events: list[dict], apply_to=None, budget_s: float = 60.0, seed: int = 0, log=None, curve=None,
        chunk: int = 5000, **cfg) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    from methods_evolution_strategies import run_relax

    from ergostat.numbers.projinfer_relax import gain
    return run_relax(events, apply_to, gain, "relax:gain", {**gain.defaults(), **cfg, "seed": seed}, budget_s, log,
                     curve, chunk, label="gain")
