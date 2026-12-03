"""modelling_perceptron as a bench method (``methods_linear.run``, the averaged perceptron):

    uv run python bench.py run --method methods_perceptron:run --only single,composite2 --size small
"""

from __future__ import annotations

import methods_linear


def run(events, apply_to=None, budget_s: float = 120.0, seed: int = 0, log=None, curve=None, **kw):
    return methods_linear.run(events, apply_to, budget_s, seed, log, curve, kind="perceptron", **kw)
