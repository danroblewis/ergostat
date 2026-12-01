"""The structure finder's vendored search (``library/templates/modelling/discover/run.py``, sdlab's kalman_lna) on a
case whose answer is known: two measured stocks, an inflow into the first and an outflow from the second declared
(the model's boundary), and a flow between them the model lacks. It runs only where the optional extra
``ergostat[discover]`` (numpy, scipy, numba) is installed, run as the finder runs it (ergostat's own interpreter,
nothing installed at runtime); elsewhere it is skipped, saying why."""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import pytest

RUN = Path(__file__).resolve().parents[1] / "ergostat" / "library" / "templates" / "modelling" / "discover" / "run.py"


def _poisson(rng: random.Random, lam: float) -> int:
    floor, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= floor:
            return k
        k += 1


def case(n: int = 240, seed: int = 1) -> dict:
    """a fills at 3 a step; a → b at 0.1 a step of a (the flow the model lacks); b drains at 0.2 a step of b."""
    rng, a, b, A, B = random.Random(seed), 20.0, 10.0, [], []
    for _ in range(n):
        A.append(a)
        B.append(b)
        moved = min(a, _poisson(rng, 0.1 * a))
        a += _poisson(rng, 3.0) - moved
        b += moved - min(b, _poisson(rng, 0.2 * b))
    return {"stocks": [{"id": "a", "unit": "items"}, {"id": "b", "unit": "items"}],
            "run": {"t": list(range(n)), "levels": {"a": A, "b": B},
                    "boundary": {"a": {"in": ["estimate"]}, "b": {"out": ["estimate"]}}},
            "budget": 60}


def search(request: dict) -> dict:
    """The search as the finder runs it (``discovery.search``): ergostat's own interpreter, a process of its own."""
    from ergostat.numbers import discovery as dv
    if dv.missing():
        pytest.skip(f"the discover extra is not installed here (no {', '.join(dv.missing())}): uv sync --extra discover")
    assert dv.search_command()[:2] == [sys.executable, str(RUN)]
    return dv.search(request)


@pytest.mark.slow
def test_the_search_finds_the_flow_the_model_lacks():
    got = search(case())
    assert "error" not in got, got.get("error")
    between = [f for f in got["flows"] if f.get("from") and f.get("to")]
    assert [(f["from"], f["to"]) for f in between] == [("a", "b")]
    assert between[0]["rate"]["form"] == "proportional" and between[0]["rate"]["stock"] == "a"
    assert 0.07 < between[0]["rate"]["k"] < 0.13                        # the truth is 0.1
    outside = {(f.get("from"), f.get("to")) for f in got["flows"] if not (f.get("from") and f.get("to"))}
    assert outside == {(None, "a"), ("b", None)}                         # only where the boundary says
    assert got["hidden"] == []
    gain = next(g for g in got["gains"] if (g["from"], g["to"]) == ("a", "b"))
    assert gain["gain"] > 20                                             # far past a number's BIC price
    assert not any(u["persistent"] for u in got["unexplained"].values())


@pytest.mark.slow
def test_a_free_series_found_driving_a_stock():
    """b drains at 0.6 of a series no model part names (x: a latency, say); a second free series is noise. Given both
    as inputs and b's outflow side as estimate or measured, the search finds b's outflow reading x, not the noise."""
    rng, a, b, A, B, X, Y = random.Random(1), 20.0, 10.0, [], [], [], []
    for i in range(240):
        x = 4.0 + 3.0 * math.sin(i / 15.0) + rng.gauss(0, 0.3)
        A.append(a)
        B.append(b)
        X.append(x)
        Y.append(10 + rng.gauss(0, 1))
        moved = min(a, _poisson(rng, 0.1 * a))
        out = min(b, _poisson(rng, 0.6 * x))
        a += _poisson(rng, 3.0) - moved
        b += moved - out
    both = ["estimate", "measured"]
    got = search({"stocks": [{"id": "a", "unit": "items"}, {"id": "b", "unit": "items"}],
                  "run": {"t": list(range(240)), "levels": {"a": A, "b": B},
                          "boundary": {"a": {"in": both}, "b": {"out": both}}},
                  "inputs": {"x": X, "noise": Y}, "budget": 60})
    assert "error" not in got, got.get("error")
    reading = [g for g in got["gains"] if g["reads"]]
    assert [(g["from"], g["to"], g["reads"]) for g in reading] == [("b", None, ["x"])]
    assert reading[0]["gain"] > 20


@pytest.mark.slow
def test_too_little_record_is_said_not_guessed():
    got = search({**case(n=8), "budget": 20})
    assert "error" in got or not [f for f in got.get("flows") or [] if f.get("from") and f.get("to")]


def test_the_core_never_imports_the_extra():
    """numpy, scipy and numba are imported only under the vendored search's folder, which ergostat never imports."""
    import ast
    root = RUN.parents[4]
    found = []
    for f in sorted(root.rglob("*.py")):
        if RUN.parent in f.parents:
            continue
        for node in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
            found += [f"{f.relative_to(root)}: {n}" for n in names if n.split(".")[0] in ("numpy", "scipy", "numba")]
    assert found == []
