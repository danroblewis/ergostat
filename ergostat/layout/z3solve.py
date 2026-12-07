"""The page solved by Z3 (invariant 14; docs/solver/proposals/solver-backends.md): the page's constraint model as SMT-LIB
text (written by the page, lib/layout/z3/smt.ts: the hard rules each guarded by a literal ``rule_NAME``, one integer
term a preference level), solved here, on the server, with Z3's Python API.

An optional extra (``ergostat[solver]``, z3-solver), imported only when a page asks for this backend; without it the
endpoint says so and the page keeps today's search. Nothing here knows what a panel is: it solves the text it is given.

The optimisation is lexicographic and anytime:

1. a first layout from the page's start (each panel the page gives alone in its row, in its order: given as
   assumptions, and those an unsatisfiable core names dropped until the rest hold);
2. each level in turn, highest first: its cost bounded below the best so far (a binary search between what is
   proved and what is had), the level fixed at its optimum once that is proved, the next level then looked at;
3. at the deadline, the best layout so far and how far down the levels it is proved.

"Why not": the hard rules only, the panel required (``need_i``) and the rules as assumptions; unsatisfiable, the core
over the rule literals, made minimal by leaving each out in turn; satisfiable, the first level whose best cost with the
panel on the page is worse than the layout's (optimised the same way, under a short deadline)."""

from __future__ import annotations

import threading
import time

RULES = ("grid", "scope", "head", "purpose", "purpose_first", "family", "filters", "axes", "once", "glance", "important")
MOST_MS = 3000                   # a solve's deadline is at most this, whatever the page asks
_ONE = threading.Semaphore(2)    # at most two solves at once: each is CPU-bound


class Missing(Exception):
    """z3-solver is not installed (the optional extra)."""


def _z3():
    try:
        import z3
    except ImportError as e:     # (the optional extra, never installed at runtime)
        raise Missing("the Z3 backend needs the optional extra: uv tool install 'ergostat[solver]' (z3-solver)") from e
    return z3


def _solver(z3, hard: str, extra: str = "", ctx=None):
    s = z3.Solver(ctx=ctx)
    s.from_string(hard.replace("(set-option :produce-unsat-cores true)", "") + "\n" + extra)
    return s


def _left(t_end: float) -> int:
    return max(1, int((t_end - time.perf_counter()) * 1000))


def optimise(z3, s, costs, n_start, t_end, rules_on=True, first_hook=None):
    """The lexicographic optimum of ``costs`` (Int terms) under ``s``, from the start (``st_k`` literals, each implying
    one of the start's terms: ``start_text``), by ``t_end``: (model, values, proved levels, first-model seconds)."""
    t0 = time.perf_counter()
    c0 = s.ctx
    rules = [z3.Bool(f"rule_{r}", c0) for r in RULES] if rules_on else []
    keep = [z3.Bool(f"st_{k}", c0) for k in range(n_start)]
    model, first = None, None
    on = list(keep)
    for _ in range(8):           # (the start repaired: what a core names dropped, until the rest hold)
        s.set(timeout=_left(t_end))
        r = s.check(*rules, *on)
        if r == z3.sat:
            model = s.model()
            break
        if r != z3.unsat:
            return None, None, 0, None
        core = {str(c) for c in s.unsat_core()}
        drop = [x for x in on if str(x) in core]
        if not drop:
            if not on:
                return None, None, 0, None          # (the rules themselves cannot hold)
            on = []
        else:
            on = [x for x in on if str(x) not in core]
    if model is None:
        s.set(timeout=_left(t_end))
        if s.check(*rules) != z3.sat:
            return None, None, 0, None
        model = s.model()
    first = time.perf_counter() - t0
    if first_hook:
        first_hook(first)
    val = lambda m, c: m.eval(c, model_completion=True).as_long()
    values = [val(model, c) for c in costs]
    proved = 0
    s.push()
    for k, c in enumerate(costs):
        lo, hi = 0, values[k]          # (proved: nothing below lo; had: hi)
        while lo < hi and time.perf_counter() < t_end:
            mid = (lo + hi) // 2
            s.set(timeout=_left(t_end))
            r = s.check(*rules, c <= mid)
            if r == z3.sat:
                model = s.model()
                values = [val(model, x) for x in costs]
                hi = values[k]
            elif r == z3.unsat:
                lo = mid + 1
            else:
                break
        if lo < hi:
            break                      # (the deadline: this level not proved)
        s.add(c == hi)
        proved = k + 1
    s.pop()
    return model, values, proved, first


def solve(hard: str, objectives: list[str], start: list[str], n_panels: int, n_links: int, deadline_ms: int = 1000) -> dict:
    """The page's best layout by the deadline: each panel's state, form, row, place; the links on; the levels' costs."""
    z3 = _z3()
    with _ONE:
        t0 = time.perf_counter()
        t_end = t0 + min(deadline_ms, MOST_MS) / 1000
        decl = "\n".join(f"(declare-const cost_{k} Int)\n(assert (= cost_{k} {x}))" for k, x in enumerate(objectives))
        ctx = z3.Context()             # (a context of its own: Z3's default one is not safe across threads)
        s = _solver(z3, hard, decl + "\n" + start_text(start), ctx)
        costs = [z3.Int(f"cost_{k}", ctx) for k in range(len(objectives))]
        parsed = time.perf_counter() - t0
        model, values, proved, first = optimise(z3, s, costs, len(start), t_end)
        out = {"ms": round((time.perf_counter() - t0) * 1000), "parse_ms": round(parsed * 1000), "first_ms": first and round(first * 1000),
               "proved": proved, "levels": len(objectives), "optimal": proved == len(objectives)}
        if model is None:
            out["result"] = "unsat" if time.perf_counter() < t_end else "timeout"
            return out
        ev = lambda e: model.eval(e, model_completion=True)
        out.update(result="sat", costs=values,
                   shown=[i for i in range(n_panels) if z3.is_true(ev(z3.Bool(f"sh_{i}", ctx)))],
                   folded=[i for i in range(n_panels) if z3.is_true(ev(z3.Bool(f"fo_{i}", ctx)))],
                   on=[k for k in range(n_links) if z3.is_true(ev(z3.Bool(f"on_{k}", ctx)))])
        out["place"] = {i: [ev(z3.Int(f"f_{i}", ctx)).as_long(), ev(z3.Int(f"r_{i}", ctx)).as_long(), ev(z3.Int(f"k_{i}", ctx)).as_long()] for i in out["shown"]}
        return out


def start_text(start: list[str]) -> str:
    """The start as literals the solver may assume: ``st_k`` implies the start's k-th term."""
    return "\n".join(f"(declare-const st_{k} Bool)\n(assert (=> st_{k} {x}))" for k, x in enumerate(start))


def why_not(hard: str, objectives: list[str], ask: list[int], costs: list[int] | None = None, deadline_ms: int = 2000) -> list[dict]:
    """For each panel asked (an index), the minimal set of rules that forbid it on the page, or the first preference
    level it would cost (its index), or nothing known by the deadline."""
    z3 = _z3()
    with _ONE:
        t0 = time.perf_counter()
        t_end = t0 + min(deadline_ms, MOST_MS) / 1000
        ctx = z3.Context()
        s = _solver(z3, hard, "", ctx)
        rules = {r: z3.Bool(f"rule_{r}", ctx) for r in RULES}
        out = []
        for i in ask:
            if time.perf_counter() >= t_end:
                break
            t = time.perf_counter()
            need = z3.Bool(f"need_{i}", ctx)
            s.set(timeout=_left(t_end))
            r = s.check(*rules.values(), need)
            if r == z3.unsat:
                core = [str(c)[5:] for c in s.unsat_core() if str(c).startswith("rule_")]
                keep = list(core)
                for c in core:          # (minimal: each left out in turn, kept out while the rest still forbid it)
                    trial = [x for x in keep if x != c]
                    s.set(timeout=_left(t_end))
                    if s.check(*[rules[x] for x in trial], need) == z3.unsat:
                        keep = trial
                out.append({"panel": i, "forbidden_by": keep, "ms": round((time.perf_counter() - t) * 1000)})
            elif r == z3.sat and costs is not None:
                # (possible: what it would cost, the first level its best layout meets less well, under a short deadline)
                decl = "\n".join(f"(declare-const cost_{k} Int)\n(assert (= cost_{k} {x}))" for k, x in enumerate(objectives))
                s2 = _solver(z3, hard, decl + f"\n(assert need_{i})", ctx)
                cs = [z3.Int(f"cost_{k}", ctx) for k in range(len(objectives))]
                m, vals, proved, _ = optimise(z3, s2, cs, 0, min(t_end, time.perf_counter() + 0.6))
                lvl = next((k for k, (a, b) in enumerate(zip(vals or [], costs)) if a != b), None)
                if vals is not None and lvl is not None and vals[lvl] > costs[lvl]:
                    out.append({"panel": i, "level": lvl, "had": costs[lvl], "would": vals[lvl], "proved": proved > lvl,
                                "ms": round((time.perf_counter() - t) * 1000)})
                else:
                    out.append({"panel": i, "possible": True, "ms": round((time.perf_counter() - t) * 1000)})
            else:
                out.append({"panel": i, "unknown": True, "ms": round((time.perf_counter() - t) * 1000)})
        return out
