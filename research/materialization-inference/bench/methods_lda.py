"""Discriminant analysis with model selection as a control loop (the modelling_lda template; ergostat/numbers/projgen)
as a benchmark method, the same loop as methods_naive_bayes.run with ``method="lda"``:

    uv run python bench.py run --method methods_lda:run --only single,numeric --conditions names --splits all

``run(events, apply_to=None, budget_s=60.0, seed=1, log=None, curve=None, chunk=5000)``; ``curve``'s ``rung`` is the
rung the model rests at (0 nearest mean, 1 LDA, 2-4 RDA, 5 QDA). Needs ergostat importable (``uv run``)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import methods_naive_bayes as _nb  # noqa: E402


def run(events: list[dict], apply_to: list[dict] | None = None, budget_s: float = 60.0, seed: int = 1, log=None,
        curve=None, chunk: int = 5000, **settings) -> list[dict]:
    return _nb.run(events, apply_to, budget_s, seed, log, curve, chunk, method="lda", **settings)


METHODS = {"lda": run}
