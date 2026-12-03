"""The modelling_annealing template's programs (docs/MODELLING_ANNEALING.md): projections inferred from the raw event
record by simulated annealing over their structure (``numbers/projinfer_annealing/anneal.py``). Every step but the
search is modelling2's own (``modelling2.py``), run against this template's own state (``<state>/modelling_annealing/
infer.db``, the same store): the fold, the profiler, the candidate finder, the validator, the writer, the drift checker
and the coverage sensors.

    modelling_annealing fold [--backfill N] [--reheat T]
        modelling2's fold (the sensor of fields-waiting); new families due a search, or grown by a quarter, reheat the
        walk to at least T
    modelling_annealing temperature
        the sensor of temperature: the walk's temperature (with any reheating asked and not yet taken)
    modelling_annealing energy | acceptance
        the sensors of the best structure's energy (bits an event) and the share of the last 50 steps accepted
    modelling_annealing anneal [--steps N] [--seconds S] [--seed N] [--t0 T] [--cooling F] [--t-min T] [--fitness F]
        the annealer: infer's pass over the sample, then at most N Metropolis steps from the kept structure (each
        cooling it), the best structure drafted as modelling2's key search drafts, then validated, proposed and judged
    modelling_annealing drift [--fitness F] [--reheat T]
        modelling2's drift checker; a written projection found drifting reheats the walk
    modelling_annealing profile | candidates | validate | write | unexplained | coverage | violations
        modelling2's, on this template's state

Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import json
import sys

from . import modelling2 as m2
from .common import note, project

NAME = "modelling_annealing"


def _store():
    from ...numbers.projinfer import store
    store.DIR = NAME                         # (this template's own state, beside modelling2's, never in it)
    return store


def _heat(level: float, why: str) -> None:
    """A reheating asked of the walk (taken at its next step: the annealer's own run holds the temperature)."""
    st = _store()
    p = project()
    with st.opened(p) as c:
        h = st.meta(c, "heat", {}) or {}
        st.set_meta(c, "heat", {**h, "n": int(h.get("n") or 0) + 1, "to": level, "taken": int(h.get("taken") or 0),
                                "why": why})


def _take_heat(c, state: dict) -> None:
    from ...numbers.projinfer_annealing import anneal as an
    st = _store()
    h = st.meta(c, "heat", {}) or {}
    if int(h.get("n") or 0) > int(h.get("taken") or 0):
        if "T" in state:
            an.heat(state, float(h.get("to") or an.REHEAT))
        st.set_meta(c, "heat", {**h, "taken": int(h.get("n") or 0)})


def fold(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} fold")
    ap.add_argument("--backfill", type=int, default=100_000)
    ap.add_argument("--chunk", type=int, default=25_000)
    ap.add_argument("--reheat", type=float, default=0.1)
    a = ap.parse_args(argv)
    st = _store()
    p = project()
    got = st.fold(p, chunk=a.chunk, backfill=a.backfill)
    with st.opened(p) as c:
        due = st.families_due(c)
        h = st.meta(c, "heat", {}) or {}
        # (what is due, and how far each grew since its last search: the same due families grown no further ask nothing
        # again; grown by another quarter, they do)
        key = json.dumps([[f, c.execute("select searched from fam where fam = ?", (f,)).fetchone()[0]] for f in due])
    if due and h.get("due") != key:
        _heat(a.reheat, f"new data: {len(due)} families of events new or grown by a quarter")
        with st.opened(p) as c:
            st.set_meta(c, "heat", {**st.meta(c, "heat", {}), "due": key})
    note(f"fold: {got['read']} events read in {got['seconds']:.2f}s; {got['fields_waiting']} fields waiting; "
         f"{len(due)} families due")
    print(got["fields_waiting"])
    return 0


def _state(c) -> dict:
    return _store().meta(c, "anneal", {}) or {}


def temperature(argv: list[str]) -> int:
    st = _store()
    p = project()
    with st.opened(p) as c:
        s = _state(c)
        h = st.meta(c, "heat", {}) or {}
    t = float(s.get("T", 0.0)) if s else 0.0
    if int(h.get("n") or 0) > int(h.get("taken") or 0):
        t = max(t, float(h.get("to") or 0.0))
    if not s:
        from ...numbers.projinfer_annealing import anneal as an
        with st.opened(p) as c:
            ready = bool(st.families_due(c))
        t = an.T0 if ready else 0.0                  # (nothing walked yet: hot once there is something to search)
    print(round(t, 6))
    return 0


def energy(argv: list[str]) -> int:
    st = _store()
    with st.opened(project()) as c:
        s = _state(c)
    print(s.get("best_energy") if s.get("best_energy") is not None else 0)
    return 0


def acceptance(argv: list[str]) -> int:
    st = _store()
    with st.opened(project()) as c:
        s = _state(c)
    print(s.get("acceptance") if s.get("acceptance") is not None else 0)
    return 0


def anneal(argv: list[str]) -> int:
    from ...numbers.projinfer_annealing import anneal as an
    ap = argparse.ArgumentParser(prog=f"{NAME} anneal")
    ap.add_argument("--steps", type=int, default=100)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--t0", type=float, default=an.T0)
    ap.add_argument("--cooling", type=float, default=an.COOLING)
    ap.add_argument("--t-min", type=float, default=an.T_MIN)
    ap.add_argument("--reheat", type=float, default=an.REHEAT)
    ap.add_argument("--unexplained", type=float, default=an.UNEXPLAINED)
    ap.add_argument("--violation", type=float, default=an.VIOLATION)
    ap.add_argument("--fitness", type=float, default=0.95)
    a = ap.parse_args(argv)
    m2.drain()
    st = _store()
    p = project()
    with st.opened(p) as c:
        state = _state(c)
        _take_heat(c, state)
        due = st.families_due(c)
        n = c.execute("select count(*) from sample").fetchone()[0]
    if state and state.get("T", 0) <= a.t_min and not due:
        note(f"anneal: cold (T {state.get('T', 0):.4f}): resting")
        return 0
    if not n:
        note("anneal: nothing sampled yet")
        return 0
    got = m2.search(p, infer_=an.searcher(state, steps=a.steps, seconds=a.seconds, seed=a.seed, t0=a.t0,
                                         cooling=a.cooling, t_min=a.t_min, reheat=a.reheat, unexplained=a.unexplained,
                                         violation=a.violation, log=note))
    with st.opened(p) as c:
        _take_heat(c, state)                          # (a reheating asked while it walked: taken now, not lost)
        st.set_meta(c, "anneal", state)
    note(f"anneal: {state.get('steps')} steps, T {state.get('T', 0):.4f}, energy {state.get('energy')} (best "
         f"{state.get('best_energy')}, infer's {state.get('seed_energy')}), {state.get('kinds')} kinds, "
         f"{got['drafts']} drafts in {got['seconds']:.1f}s")
    m2.onward(p, a.fitness)
    return 0


def drift(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} drift")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--reheat", type=float, default=0.1)
    a = ap.parse_args(argv)
    m2.drain()
    _store()
    p = project()
    got = m2.drift_all(p, a.fitness)
    if got["drifting"]:
        _heat(a.reheat, f"drift: {got['drifting']} written projections drifting")
    note(f"drift: {got['checked']} checked, {got['drifting']} drifting, {got['violations']} violations")
    return 0


def main(argv: list[str]) -> int:
    st = _store()
    was = "modelling2"
    try:
        return _main(argv)
    finally:
        st.DIR = was                                  # (a process that runs others after it: theirs again)


def _main(argv: list[str]) -> int:
    _store()
    cmds = {"fold": fold, "temperature": temperature, "energy": energy, "acceptance": acceptance, "anneal": anneal,
            "drift": drift, "profile": m2.profile, "candidates": m2.candidates, "validate": m2.validate,
            "write": m2.write, "unexplained": m2.unexplained, "coverage": m2.coverage, "violations": m2.violations}
    if not argv or argv[0] not in cmds:
        print(f"usage: {NAME} {{{','.join(cmds)}}} ...", file=sys.stderr)
        return 2
    return cmds[argv[0]](argv[1:])
