"""The structure finder's search: sdlab's kalman_lna (vendored here, see VENDORED.md), run on one request.

    python run.py [REQUEST.json]        (ergostat's own interpreter; the request on standard input when no file is named)

The request is sdlab's (``sdlab/discovery/api.py``): ``{"stocks": [{"id", "unit"?, "final"?, "group"?}], "run": {"t":
[step, ...], "levels": {id: [level or null, ...]}}, "inputs"?: {name: [value per step]}, "budget"?: seconds}``. The
answer, printed as one JSON line, is api.py's: ``{flows, hidden, unexplained, nll, lag, outliers, atoms, computeMs,
trace, ...}``, every number plain and no inf or NaN, with ``gains`` (each flow between two measured stocks and what
it gains in log-likelihood, below); or ``{"error": "..."}`` with exit status 1. ``run.boundary`` (``{stock: {"in":
["estimate"], "out": [...]}}``) is the model's own boundary, passed to kalman_lna as declared (its boundary.py): an
outside flow only where the model has one, so what it finds between the stocks is what the model lacks.

``budget`` (seconds, default kalman_lna's BUDGET, 100) bounds the whole search: it is kalman_lna's own budget
(``kalman_budget``) and the timer its nested deadlines read (``outer_left``), so the parts it calls in turn share it;
past it the search stops and says so. Ergostat never imports this file nor anything beside it: they need numpy, scipy
and numba, the optional extra ``ergostat[discover]`` (pyproject.toml), installed with ergostat, never at runtime;
ergostat's core is the standard library. ``discovery.py`` runs it in a process of its own with ergostat's interpreter."""

from __future__ import annotations

import json
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # the vendored sdlab package beside this file

STRATEGY = "kalman_lna"


class OverBudget(BaseException):
    """The budget ran out: BaseException, so no ``except Exception`` in the search swallows it."""


def discover(request: dict) -> dict:
    """``api.discover`` with the strategy fixed to kalman_lna and its budget passed through (api.py builds its own
    options and has no budget)."""
    from sdlab.discovery import api
    from sdlab.discovery.strategies import kalman_lna
    from sdlab.discovery.strategies.kalman_lna.run import BUDGET

    began = time.perf_counter()
    budget = float(request.get("budget") or BUDGET)
    stocks = [{k: s[k] for k in ("id", "unit", "final", "group") if k in s} for s in request["stocks"]]
    run = {"t": list(request["run"]["t"]), "levels": dict(request["run"]["levels"])}
    if isinstance(request["run"].get("boundary"), dict):                 # the model's boundary, declared (boundary.py)
        run.update(boundary=request["run"]["boundary"], boundary_declared=True)
    opts: dict = {"eras": None, "kalman_budget": budget}
    inputs = {k: list(v) for k, v in (request.get("inputs") or {}).items() if v is not None}
    if inputs:
        opts["inputs"] = inputs

    def over(*_):
        raise OverBudget(f"the search ran past its budget of {budget:g} s")

    if hasattr(signal, "setitimer"):
        signal.signal(signal.SIGALRM, over)
        signal.setitimer(signal.ITIMER_REAL, budget)
    try:
        r = kalman_lna.identify(stocks, run, opts) or {}
    finally:
        if hasattr(signal, "setitimer"):
            signal.setitimer(signal.ITIMER_REAL, 0)
    flows = r.get("flows") or []
    out = {k: v for k, v in r.items() if k not in ("matrix", "eras", "inferred_levels")}
    out.update(flows=flows, strategy=STRATEGY, hidden=hidden_of(r, [s["id"] for s in stocks], inputs),
               unexplained=api.unexplained(flows, stocks, run, inputs or None),
               gains=gains(flows, stocks, run, inputs or None),
               computeMs=round(1000 * (time.perf_counter() - began)))
    return api.jsonable(out)


def hidden_of(r: dict, ids: list[str], inputs: dict) -> list[str]:
    """The stocks nobody measures in an answer: kalman_lna's own ``hidden``, and every other state it gives levels
    for or a flow runs from or to that is neither a searched stock nor an input. Its later stages (hidden_transit,
    rows.py) put a hidden stock on the flows and in ``inferred_levels`` but not in ``hidden``: read from that alone, a
    plain A -> H -> B was answered with ``hidden: []`` and its flows through H were no finding at all
    (docs/research/discovery-scoring.md)."""
    out = [h for h in r.get("hidden") or [] if h]
    for x in [*(r.get("inferred_levels") or {}), *(f.get(k) for f in r.get("flows") or [] for k in ("from", "to"))]:
        if x and x not in ids and x not in (inputs or {}) and x not in out:
            out.append(x)
    return out


def _reads(f: dict) -> list[str]:
    """The names a flow's rate reads (stocks or inputs)."""
    out = []
    for r in [f.get("rate") or {}, *(f.get("rates") or [])]:
        out += [r.get("stock")] + [x.get("stock") for x in r.get("terms") or []]
    return [x for x in out if x]


def gains(flows: list[dict], stocks: list[dict], run: dict, inputs: dict | None) -> list[dict]:
    """Each flow between two measured stocks, and each outside flow whose rate reads an input (a free series), with
    what it gains in log-likelihood: the one-step changes of the measured stocks it moves, Gaussian with one variance
    a stock, with every flow found against with every flow but it (``(n/2) log(SSE without / SSE with)`` summed over
    them). None at all when a flow reads a stock nobody measures (a hidden one): its levels are the filter's, not the
    record's."""
    import math

    import numpy as np
    from sdlab.discovery.simulate import Model, levels_array

    ids = [s["id"] for s in stocks]
    if not flows or any(f.get(k) not in (None, *ids) for f in flows for k in ("from", "to")):
        return []
    A = levels_array(run["levels"], ids)
    t = np.asarray(run["t"], dtype=float)
    ins = {"t": run["t"], "values": inputs} if inputs else None
    try:
        def sse(fl: list[dict]) -> tuple[np.ndarray, int]:
            r = A[:, 1:] - Model(fl, ids, inputs=ins).step(A[:, :-1], t[1:])
            ok = np.isfinite(r).all(axis=0)
            return (r[:, ok] ** 2).sum(axis=1), int(ok.sum())
        full, n = sse(flows)
        out = []
        for i, f in enumerate(flows):
            reads = sorted(set(_reads(f)) & set(inputs or {}))
            if not (f.get("from") and f.get("to")) and not reads:
                continue                                     # (an outside flow reading no input: the model's own side)
            ends = {x for x in (f.get("from"), f.get("to")) if x in ids}
            less, _ = sse(flows[:i] + flows[i + 1:])
            g = sum(0.5 * n * math.log(max(less[k], 1e-12) / max(full[k], 1e-12)) for k in {ids.index(x) for x in ends})
            out.append({"from": f.get("from"), "to": f.get("to"), "reads": reads, "gain": round(g, 3), "points": n})
        return out
    except (ValueError, KeyError, IndexError, FloatingPointError, np.linalg.LinAlgError):
        return []


def main(argv: list[str]) -> int:
    try:
        text = Path(argv[0]).read_text(encoding="utf-8") if argv else sys.stdin.read()
        request = json.loads(text)
        out = discover(request)
    except OverBudget as e:
        print(json.dumps({"error": str(e), "over_budget": True}), flush=True)
        return 1
    except Exception as e:                                     # said, never a traceback for the caller to parse
        print(json.dumps({"error": f"{type(e).__name__}: {e}"[:2000]}), flush=True)
        return 1
    print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
