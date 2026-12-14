"""modelling_kiefer_wolfowitz as a benchmark method (methods_relax.py): ``run(events, apply_to=None, budget_s=60.0, seed=0, log=None,
curve=None)``, e.g. ``uv run python bench.py run --method methods_kiefer_wolfowitzun``."""

from __future__ import annotations

import methods_relax


def run(events, apply_to=None, budget_s: float = 60.0, seed: int = 0, log=None, curve=None, **knobs):
    return methods_relax.run(events, apply_to, budget_s=budget_s, seed=seed, method="kiefer_wolfowitz", log=log, curve=curve,
                             **knobs)
