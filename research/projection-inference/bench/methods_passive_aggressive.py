"""modelling_passive_aggressive as a bench method (``methods_linear.run``, PA-I; ``C`` the aggressiveness):

    uv run python bench.py run --method methods_passive_aggressive:run --only single,composite2 --size small
"""

from __future__ import annotations

import methods_linear


def run(events, apply_to=None, budget_s: float = 120.0, seed: int = 0, log=None, curve=None, C: float = 0.1, **kw):
    return methods_linear.run(events, apply_to, budget_s, seed, log, curve, kind="pa", C=C, **kw)
