"""The modelling_oneplusone template's programs (docs/MODELLING_ONEPLUSONE.md): materializations inferred from the raw event
record as modelling2 infers them, then improved by a (1+1) evolution strategy whose step size is held by Rechenberg's
1/5 success rule (numbers/projinfer_oneplusone). The plumbing is modelling2's (the fold, the profile, the key search,
the candidates, the validator, the writer, the judge, the healer, the sensors of coverage): every command modelling2
has is run as modelling2 runs it, on this template's own state (``<state>/modelling_oneplusone/infer.db``, never
modelling2's). What is this template's own:

    modelling_oneplusone keys --fitness F [--seed N]
        the key finder: projinfer's search over the sample (as modelling2's), its new families added to the parent;
        the parent's kinds drafted for the candidate finder, and the drafts taken onward (candidates, validated,
        proposed, judged) as modelling2's are
    modelling_oneplusone evolve --seed N [--seconds S] [--generations G] [--fitness F]
        the evolver: generations of the (1+1)-ES for at most S seconds (G at most) on the newest sampled events: one
        child a generation, kept when its bits and its blunt share are no worse; when the parent changed, its kinds
        drafted and taken onward
    modelling_oneplusone step-size --gain K
        the step-size controller: ln sigma stepped by K x (success rate - 0.2) while the rate is outside 0.2 +- 0.1
    modelling_oneplusone success-rate | log-step-size | parent-unexplained | children-kept | children-dropped |
                         children-refused
        the sensors: the last 20 children's success rate; ln sigma; the parent's blunt share (events unexplained or
        breaking an invariant); the children kept, dropped, refused (better bits, a worse blunt share), running totals

Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

from . import modelling2 as m2
from .common import note, project

NAME = "modelling_oneplusone"
ES = "oneplusone"            # the strategy's state, in the store's meta
THEIRS = "oneplusone-search-drafts"   # projinfer's own drafts, from the last search


def _path_of(p) -> Path:
    d = Path(p.dir) / NAME
    d.mkdir(parents=True, exist_ok=True)
    return d / "infer.db"


def _own_state():
    """modelling2's programs, on this template's state, for the length of one command (scoped: put back after)."""
    from ...numbers.projinfer import store
    return store.folder(NAME)


def _load(c, seed: int | None = None) -> dict:
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer_oneplusone import evolve as ev
    s = st.meta(c, ES)
    if s is None:
        s = ev.fresh(seed or 0)
    return s


def _ctx(c, s: dict, most: int):
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer import templates as tp
    from ...numbers.projinfer_oneplusone import evolve as ev
    evs = st.sample_events(c)
    tp.ACTIVE.clear()
    tp.ACTIVE.update(st.miner(c).messages())
    ctx = ev.Ctx(m2.inherit(evs), s.get("readings") or [], most=most, lives=s.get("lives"))
    ctx.once = set(s.get("once") or [])
    return ctx


def _publish(p, c, s: dict, ctx, scorer) -> int:
    """The parent's kinds as the candidate finder's drafts (a kind unchanged since the search drafted it keeps that
    draft)."""
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer_oneplusone import emit as em
    for f, x in ctx.st.items():
        s.setdefault("fam_st", {})[f] = list(x)
    d = em.drafts(s["parent"], ctx, s.get("fam_st") or {}, scorer, st.meta(c, THEIRS, {}), s.get("seeds") or {})
    st.set_meta(c, "drafts", d)
    return len(d)


def keys(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} keys")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--events", type=int, default=8000)
    a = ap.parse_args(argv)
    m2.drain()
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer_oneplusone import evolve as ev
    p = project()
    got = m2.search(p, front="infer")
    with st.opened(p) as c:
        theirs = st.meta(c, "drafts", {})
        st.set_meta(c, THEIRS, theirs)
        s = _load(c, a.seed)
        before = {ev.kjson(k) for k in s["parent"]["kinds"]}
        added = ev.seed(s, theirs, got["result"])
        ctx = _ctx(c, s, a.events)
        new = [k for k in s["parent"]["kinds"] if ev.kjson(k) not in before]
        s["once"] = sorted(set(s.get("once") or []) | ev.once_fams(ctx, new))
        ctx.once = set(s["once"])
        scorer = ev.Scorer(ctx)
        s["parent_score"] = scorer.total(s["parent"])
        n = _publish(p, c, s, ctx, scorer)
        st.set_meta(c, ES, s)
    note(f"keys: {got['classes']} classes, {got['keys']} keys written; {added} kinds added to the parent "
         f"({len(s['parent']['kinds'])} kinds, {n} drafts) in {got['seconds']:.1f}s")
    m2.onward(p, a.fitness)
    return 0


def evolve(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} evolve")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--generations", type=int, default=200)
    ap.add_argument("--events", type=int, default=8000)
    ap.add_argument("--fitness", type=float, default=0.95)
    a = ap.parse_args(argv)
    m2.drain()
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer_oneplusone import evolve as ev
    p = project()
    t0 = time.perf_counter()
    with st.opened(p) as c:
        s = _load(c, a.seed)
        s["seed"] = a.seed
        if not s["parent"]["kinds"] and not s.get("seen"):
            note("evolve: no parent yet (the key finder seeds it)")
            return 0
        ctx = _ctx(c, s, a.events)
        scorer = ev.Scorer(ctx)
        before = ev.canon(s["parent"])
        first = scorer.total(s["parent"])
        made = kept = refused = 0
        while made < a.generations and time.perf_counter() - t0 < a.seconds:
            r = ev.generation(s, ctx, scorer)
            if r is None:
                break
            made += 1
            kept += r["kept"]
            refused += r["refused"]
        changed = ev.canon(s["parent"]) != before
        s["parent_score"] = scorer.total(s["parent"])
        if changed:
            _publish(p, c, s, ctx, scorer)
        st.set_meta(c, ES, s)
    sc_ = s["parent_score"]
    note(f"evolve: {made} children ({kept} kept, {refused} refused by the blunt measure), sigma "
         f"{math.exp(s['log_sigma']):.3f}; parent {first['bits']:.0f} -> {sc_['bits']:.0f} bits, blunt "
         f"{first['blunt']:.3f} -> {sc_['blunt']:.3f}, {sc_['kinds']} kinds ({time.perf_counter() - t0:.1f}s)")
    if changed:
        m2.onward(p, a.fitness)
    return 0


def step_size(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} step-size")
    ap.add_argument("--gain", type=float, default=0.2)
    a = ap.parse_args(argv)
    m2.drain()
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer_oneplusone import evolve as ev
    p = project()
    with st.opened(p) as c:
        s = _load(c)
        step = ev.control(s, a.gain)
        st.set_meta(c, ES, s)
    note(f"step-size: success rate {ev.success_rate(s):.2f}, ln sigma {step:+.4f} -> {s['log_sigma']:.4f}")
    print(json.dumps({"out": "step-size-changes", "moved": round(step, 6)}))
    return 0


def _reading(what) -> int:
    from ...numbers.projinfer import store as st
    p = project()
    with st.opened(p) as c:
        s = _load(c)
    print(what(s))
    return 0


def _sensor(fn):
    return lambda argv: _reading(fn)


def _rate(s):
    from ...numbers.projinfer_oneplusone import evolve as ev
    return round(ev.success_rate(s), 4)


CMDS = {"keys": keys, "evolve": evolve, "step-size": step_size,
        "success-rate": _sensor(_rate),
        "log-step-size": _sensor(lambda s: round(s["log_sigma"], 6)),
        "parent-unexplained": _sensor(lambda s: (s.get("parent_score") or {}).get("blunt", 1.0)
                                      if s["parent"]["kinds"] or s.get("seen") else 0.0),
        "children-kept": _sensor(lambda s: s["kept"]),
        "children-dropped": _sensor(lambda s: s["dropped"]),
        "children-refused": _sensor(lambda s: s["refused"])}


def main(argv: list[str]) -> int:
    theirs = {"fold": m2.fold, "profile": m2.profile, "keys-due": m2.keys_due, "candidates": m2.candidates,
              "validate": m2.validate, "write": m2.write, "drift": m2.drift, "unexplained": m2.unexplained,
              "coverage": m2.coverage, "violations": m2.violations}
    cmds = {**theirs, **CMDS}
    if not argv or argv[0] not in cmds:
        print(f"usage: {NAME} {{{','.join(cmds)}}} ...", file=sys.stderr)
        return 2
    with _own_state():
        return cmds[argv[0]](argv[1:])
