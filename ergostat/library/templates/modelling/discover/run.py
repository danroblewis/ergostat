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
               limits=limits(flows, stocks, run, inputs or None, r.get("inferred_levels") or {}),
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
    record's.

    With it, what ergostat asks of a flow beyond its gain (discovery.py, ``conserves`` and ``holds``): ``ends``, the
    gain on each stock it moves on its own (a flow between two stocks conserves when each gains: what one loses the
    other gains; two that only move together on shared load fit one end and hurt the other); and for an outside flow
    reading an input, ``halves``: in each half of the window, how much of the flow's moves fall in it (``moves``: the
    variance of its amounts there over the whole window's) and, with its size refitted there (``k``, 1 the size
    found), what it gains there over a constant (``gain``, ``points``)."""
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
            ends = [x for x in (f.get("from"), f.get("to")) if x in ids]
            others = flows[:i] + flows[i + 1:]
            less, _ = sse(others)
            each = {x: 0.5 * n * math.log(max(less[ids.index(x)], 1e-12) / max(full[ids.index(x)], 1e-12)) for x in ends}
            row = {"from": f.get("from"), "to": f.get("to"), "reads": reads, "gain": round(sum(each.values()), 3),
                   "points": n, "ends": {x: round(v, 3) for x, v in each.items()}}
            if reads and not (f.get("from") and f.get("to")):
                row["halves"] = halves(f, others, ends[0], ids, A, t, ins)
            out.append(row)
        return out
    except (ValueError, KeyError, IndexError, FloatingPointError, np.linalg.LinAlgError):
        return []


def halves(f: dict, others: list[dict], st: str, ids: list[str], A, t, ins: dict | None) -> list[dict]:
    """In each half of the window, the outside flow ``f`` of ``st`` (reading an input) against what the other flows
    leave of st's one-step changes: the share of the flow's moves there, its size refitted there, and what it gains
    there over a constant (``gains``)."""
    import math

    import numpy as np
    from sdlab.discovery.simulate import Model

    k = ids.index(st)
    left = A[k, 1:] - Model(others, ids, inputs=ins).step(A[:, :-1], t[1:])[k]
    amount = Model([f], ids, inputs=ins).change(A[:, :-1], t[1:])[k]
    ok = np.isfinite(left) & np.isfinite(amount)
    left, amount = left[ok], amount[ok]
    whole = float(amount.var()) if len(amount) > 2 else 0.0
    out = []
    for part in (slice(0, len(left) // 2), slice(len(left) // 2, len(left))):
        e, a = left[part], amount[part]
        n = len(e)
        if n < 3 or whole <= 0:
            out.append({"moves": 0.0, "k": None, "gain": 0.0, "points": n})
            continue
        sse0 = float(((e - e.mean()) ** 2).sum())
        X = np.column_stack([np.ones(n), a])
        b = np.linalg.lstsq(X, e, rcond=None)[0]
        sse1 = float(((e - X @ b) ** 2).sum())
        out.append({"moves": round(float(a.var()) / whole, 3), "k": round(float(b[1]), 4),
                    "gain": round(0.5 * n * math.log(max(sse0, 1e-12) / max(sse1, 1e-12)), 3), "points": n})
    return out


NAME = r"[\w~.\-]"         # what a stock's or an input's name is made of (they hold '-', so an expression is not Python)


def evaluate(expr: str, columns: dict) -> tuple | None:
    """An expression rate (kalman_lna's ``form: expr``: ``min``, ``max``, ``ceil``, ``abs``, arithmetic and comparisons
    of names) over arrays: ``(its value each step, the names it read, the arms of its outermost min)``, or None when it
    names something not in ``columns`` or is no such expression. The search's own answer, read in the search's process,
    never in ergostat's."""
    import ast
    import re

    import numpy as np

    text, env, read = expr, {}, []
    for i, n in enumerate(sorted(columns, key=len, reverse=True)):
        pat = rf"(?<!{NAME}){re.escape(n)}(?!{NAME})"
        if re.search(pat, text):
            text = re.sub(pat, f"_v{i}", text)
            env[f"_v{i}"] = np.asarray(columns[n], dtype=float)
            read.append(n)
    mins: list = []

    def arms(a):
        got = np.broadcast_arrays(*[np.asarray(x, dtype=float) for x in a])
        return np.vstack([np.atleast_1d(x) for x in got])

    def lo(*a):
        s = arms(a)
        mins.append((a, s.argmin(axis=0)))
        return s.min(axis=0)
    funcs = {"min": lo, "max": lambda *a: arms(a).max(axis=0), "ceil": np.ceil, "abs": np.abs}
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Compare, ast.Call, ast.Name, ast.Constant, ast.Load,
               ast.operator, ast.unaryop, ast.cmpop)
    for node in ast.walk(tree):
        if not isinstance(node, allowed) or (isinstance(node, ast.Name) and node.id not in env and node.id not in funcs):
            return None
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in funcs):
            return None
    try:
        with np.errstate(all="ignore"):
            v = eval(compile(tree, "<rate>", "eval"), {"__builtins__": {}}, {**env, **funcs})   # noqa: S307 (checked)
    except (ArithmeticError, ValueError, TypeError):
        return None
    return np.asarray(v, dtype=float), read, (mins[-1] if mins else None)


def limits(flows: list[dict], stocks: list[dict], run: dict, inputs: dict | None, hidden: dict) -> list[dict]:
    """Each flow kalman_lna wrote as an expression with a ``min`` (a capacity search's ``min(a X, b Y)``, a tracker's
    ``max(0, min(H, ceil(X / a)) - S)``, a capped move's ``min(a X, max(0, room))``) moving a searched stock: a flow
    held at a limit. ergostat reads a flow's inputs from its ``stock`` and ``terms`` only, so such a flow read nothing
    and was dropped (docs/research/discovery-scoring.md); here it is said with its evidence: the expression and the
    names it reads, the limit (its constant arm, else the min's last arm, the capacity), the share of the steps the
    limit binds (``binds``, ``bound`` of ``points``), the names that are higher while it binds than while it does not
    (``rises``), and what it gains on each stock it moves (its amounts against what the other flows leave of the
    stock's one-step changes)."""
    import math

    import numpy as np
    from sdlab.discovery.simulate import Model, levels_array

    ids = [s["id"] for s in stocks]
    A = levels_array(run["levels"], ids)
    t = np.asarray(run["t"], dtype=float)
    T = A.shape[1]
    if T < 3:
        return []
    cols = {n: A[i, :-1] for i, n in enumerate(ids)}             # a step reads the levels at its start ...
    for n, v in (inputs or {}).items():                          # ... and an input at its end (simulate.Model)
        if len(v) == T:
            cols[n] = np.nan_to_num(np.asarray(v, dtype=float)[1:])
    for n, v in (hidden or {}).items():
        if n not in cols and len(v) >= T - 1:
            cols[n] = np.asarray(v, dtype=float)[:T - 1]
    ins = {"t": run["t"], "values": inputs} if inputs else None
    try:
        left = A[:, 1:] - Model(flows, ids, inputs=ins).step(A[:, :-1], t[1:])   # (an expression flow moves nothing)
    except (ValueError, KeyError, IndexError, FloatingPointError):
        return []
    out = []
    for f in flows:
        rates = [f.get("rate") or {}, *(f.get("rates") or [])]
        expr = next((r.get("expr") for r in rates if r.get("form") == "expr" and "min(" in str(r.get("expr"))), None)
        ends = [x for x in (f.get("from"), f.get("to")) if x in ids]
        if expr is None or not ends:
            continue
        got = evaluate(expr, cols)
        if got is None or got[2] is None:
            continue
        value, read, (args, which) = got
        amount = np.maximum(0.0, np.nan_to_num(np.broadcast_to(value, (T - 1,)).astype(float)))
        each = {}
        for x in ends:
            k = ids.index(x)
            e = left[k]
            moved = amount if x == f.get("to") else -amount
            ok = np.isfinite(e)
            without, with_ = float((e[ok] ** 2).sum()), float(((e - moved)[ok] ** 2).sum())
            each[x] = 0.5 * int(ok.sum()) * math.log(max(without, 1e-12) / max(with_, 1e-12))
        const = [i for i, a in enumerate(args) if np.ndim(a) == 0 or np.ptp(np.asarray(a, dtype=float)) == 0]
        cap = const[0] if const else len(args) - 1
        bound = np.broadcast_to(which, (T - 1,)) == cap
        rises = sorted(n for n in read if n not in ends and bound.any() and (~bound).any()
                       and float(cols[n][bound].mean()) > float(cols[n][~bound].mean()))
        out.append({"from": f.get("from"), "to": f.get("to"), "expr": expr, "reads": sorted(read),
                    "limit": float(np.asarray(args[cap], dtype=float).ravel()[0]) if const else None,
                    "binds": round(float(bound.mean()), 4), "bound": int(bound.sum()), "points": T - 1,
                    "rises": rises, "gain": round(sum(each.values()), 3), "ends": {x: round(v, 3) for x, v in each.items()}})
    return out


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
