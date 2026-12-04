"""The joint structure search (docs/proposals/joint-structure-search.md, stage 3, section 16): one current system,
changed a move at a time, every move judged by the whole system's joint score (``dyninfer.bits``: held-out code
length plus structure, the projection layer's bits included) on held-out time inside the record it was given.

It starts from stage 1's layered result (the projections it is handed, dyninfer's layers on them) and improves it:

- **moves at three sizes** (``moves``): part edits (re-key, split or merge a projection by key evidence, add a
  projection, merge two states, remove a stock or add a sum stock, remove a flow, a law's driver, a law's gated form,
  an input's time scale), whole loops (add, remove, flip, re-lag, replace: "B supersedes A"), structure (nest or
  un-nest a cascade, aggregate a per-object projection into counts, re-root);
- **compound moves for the valleys by construction** (``system``): a system is a change set against the base, and a
  projection change has the layers above built again on it (its stocks, the flows between them, the loops on them),
  so a split carries the flow between its halves, an added kind of object its stocks and its loop, a re-root
  everything that hangs off the new root;
- **proposers** (``proposers``): the prototype proposer for keys (knn / nearest-centroid prototypes, moved by LVQ),
  the parts and the loops (a least-squares surrogate screens sensors and gates before the score);
- **schedulers** (``schedule``): greedy / annealing with shadow branches (the default), challengers on a stall
  (another root, rebuilt and compared whole), a population of change sets (genetic).

**Never changed**: the owner's declared projections and their parts, dormant structure and what the held-out record
never moves (``numbers/exercised.py``), a key that is another projection's.

**The interface** (what modelling3 calls; the proposal's section 16 has it in full):

- ``improve(events, projections, cut, ...)`` -> a dyninfer model (``dyninfer.infer``'s shape: what ``dyndraft.drafts``
  reads) of the improved system over all the events, learnt up to ``cut``, with ``model["search"]``: the accepted
  changes, the score before and after, every judged move, the cost.
- ``proposals(model)`` -> the accepted changes as proposals the change pipeline can take: the projections the search
  added or re-keyed as projection drafts (modelling2's candidate form: a YAML body with a key, ``when:`` conditions
  and states), the dynamics as dyndraft's drafts of the improved model, each marked inferred with the bits it saved.

Standard library only; the cost of a step is bounded (``schedule.PER_STEP`` moves, each re-scored by its cone, a
projection change built once and cached), the score linear in the events."""

from __future__ import annotations

import time

from .. import bits as bt
from .. import laws
from . import moves
from . import projections
from . import proposers
from . import schedule
from . import system
from .changes import proposals

__all__ = ["improve", "proposals", "search", "realise", "moves", "projections", "proposers", "schedule", "system"]


def search(events: list[dict], projections_: list[dict], cut: float | None = None,
           budget_s: float | None = schedule.CAP_S, mode: str = "anneal", seed: int = 0, declared=(), log=None,
           challengers: bool = True, temperature: float = schedule.T0, work: float | None = schedule.WORK,
           apart=()) -> dict:
    """The search alone, on the events up to ``cut`` (its moves judged on their newest ``system.HOLD_OUT``), within
    ``work`` units of work (``schedule.Budget``; None: no bound but ``budget_s``) and ``budget_s`` seconds of wall time
    (a ceiling): ``{"changes", "score", "start", "steps", "history", "branches", "challengers", "mode", "seconds",
    "work", "stopped", "context"}``."""
    say = log or (lambda *a: None)
    t0 = time.perf_counter()
    budget = schedule.Budget(budget_s, work)
    ctx = system.Context(events, projections_, cut, declared=declared, apart=apart)
    budget.ctx = ctx
    if mode == "population":
        # (the population's seeds: the moves that pay alone on the start, judged once)
        first = schedule.Anneal(ctx, temperature=0.0, seed=seed, budget=budget, max_steps=1, log=say)
        s0 = ctx.score(ctx.system([]))
        first.step([], s0, None)
        good = sorted((h for h in first.history if (h.get("delta") or 0) <= -schedule.EPS), key=lambda h: h["delta"])
        cands = {c.label(): c for c in first.candidates([])}
        seeds = [[cands[h["move"]]] for h in good[:6] if h["move"] in cands]
        got = schedule.Population(ctx, seed=seed, budget=budget, log=say).run(seeds)
        got.update(steps=first.steps, branches=[])
    else:
        got = schedule.Anneal(ctx, temperature=0.0 if mode == "greedy" else temperature, seed=seed, budget=budget,
                              log=say).run()
    got["challengers"] = []
    if challengers and not budget.out():
        ch = schedule.challenge(ctx, got["changes"], got["score"], budget, seed=seed, log=say)
        got["challengers"] = ch["challengers"]
        if ch["winner"]:
            got.update(changes=ch["changes"], score=ch["score"], winner=ch["winner"])
    got.update(mode=mode, seconds=round(time.perf_counter() - t0, 3), context=ctx, work=round(ctx.stats["work"], 1),
               stopped=budget.why())
    # (the loops the search judged, carried into the model made over the whole record)
    got["pinned"] = moves.PinLoops.of(ctx.system(got["changes"]), ctx.system([]))
    return got


def realise(events: list[dict], projections_: list[dict], cut: float | None, changes: list, declared=(),
            b_loop: float | None = None) -> dict:
    """A change set made over all the events (observed), learnt up to ``cut``: a dyninfer model as ``dyninfer.infer``
    returns it (stocks, flows, readings, loops, controllers, handed, transient, predict, bits, record), the projection
    layer's bits in its score."""
    ctx = system.Context(events, projections_, None, hold_out=0.0, declared=declared, b_loop=b_loop, learn_to=cut)
    m = ctx.system(changes)
    rec = m["record"]
    m["predict"] = laws.predictor(rec, m)
    # (the dynamics' bits as stage 1 reports them, the projection layer's apart: ``bits["projection_layer"]``)
    m["bits"] = bt.score(rec, {**m, "projection_bits": 0.0}, b_loop=bt.B_LOOP if b_loop is None else b_loop)
    m["bits"]["projection_layer"] = m.get("projection_bits")
    m["projections"] = ctx.projections(changes)
    return m


def unsaid(c, projections_: list[dict]) -> bool:
    """A change the model cannot say: two states merged in a projection given as its members (the model's own, not a
    key on kinds of event): no projection draft says the merge (``changes.proposals``), so stocks and flows on the
    merged state (``cancelled+submitted``) would name a state the model's projection does not have."""
    if c.kind != "merge two states":
        return False
    p = next((x for x in projections_ if x.get("name") == c.kw.get("target")), None)
    return p is not None and not projections.is_spec(p)


def improve(events: list[dict], projections_: list[dict], cut: float | None = None,
            budget_s: float | None = schedule.CAP_S, mode: str = "anneal", seed: int = 0, declared=(), log=None,
            challengers: bool = True, sayable: bool = False, work: float | None = schedule.WORK, apart=()) -> dict:
    """The improved system over ``events`` (learnt up to ``cut``) as a dyninfer model, with ``model["search"]``.
    ``sayable``: realised with only the changes the model can say (``unsaid`` left out, and said in
    ``model["search"]["unsaid"]``), as a model drafted from it must be."""
    got = search(events, projections_, cut, budget_s=budget_s, mode=mode, seed=seed, declared=declared, log=log,
                 challengers=challengers, work=work, apart=apart)
    if sayable and any(unsaid(c, projections_) for c in got["changes"]):
        ctx_ = got["context"]
        got["unsaid"] = [c.label() for c in got["changes"] if unsaid(c, projections_)]
        got["changes"] = [c for c in got["changes"] if not unsaid(c, projections_)]
        got["pinned"] = moves.PinLoops.of(ctx_.system(got["changes"]), ctx_.system([]))
    m = realise(events, projections_, cut, got["changes"] + [got["pinned"]], declared=declared)
    ctx = got.pop("context")
    m["search"] = {**{k: v for k, v in got.items() if k != "changes"},
                   "changes": [c.to_dict() for c in got["changes"]], "accepted": got["changes"],
                   "saved": round(got["start"] - got["score"], 3), "cost": ctx.stats, "step_s": ctx.step}
    return m
